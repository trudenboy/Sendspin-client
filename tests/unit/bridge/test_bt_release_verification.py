"""Regression tests for verified BT adapter release (#630)."""

from __future__ import annotations

import threading
from types import SimpleNamespace
from typing import Any

from sendspin_bridge.bluetooth.adapter_session import AdapterHandle, LinkState
from sendspin_bridge.bluetooth.address import DeviceAddress
from sendspin_bridge.bluetooth.bluez import Adapter, DeviceInfo, Outcome
from sendspin_bridge.bluetooth.device import BluetoothDevice
from sendspin_bridge.bluetooth.manager import BluetoothManager
from sendspin_bridge.bluetooth.release import BtReleaseOutcome
from sendspin_bridge.bridge.client import SendspinClient
from sendspin_bridge.services.audio.playback_health import PlaybackHealthMonitor


class _ScriptedBtManager:
    """Minimal BluetoothManager stub with scripted disconnect and link probes."""

    def __init__(
        self,
        *,
        disconnect_return: bool = True,
        disconnect_exc: Exception | None = None,
        last_disconnect_error: str | None = None,
        link_states: list[LinkState | Exception] | None = None,
        connected: bool = True,
    ):
        self.adapter_handle = AdapterHandle()
        self.mac_address = "AA:BB:CC:DD:EE:FF"
        self.device_name = "TestSpeaker"
        self.connected = connected
        self._disconnect_return = disconnect_return
        self._disconnect_exc = disconnect_exc
        self.last_disconnect_error = last_disconnect_error
        self._link_states = list(link_states or [LinkState.DISCONNECTED])
        self.applied_states: list[bool] = []
        self.calls: list[str] = []
        self.cancelled = False
        self.reclaimed = False

    def cancel_reconnect(self) -> None:
        self.cancelled = True

    def allow_reconnect(self) -> None:
        self.reclaimed = True

    def apply_connected_state(self, value: bool) -> None:
        self.connected = bool(value)
        self.applied_states.append(bool(value))

    def disconnect_device(self, *, update_connected_state: bool = True) -> bool:
        self.calls.append("disconnect")
        if self._disconnect_exc is not None:
            raise self._disconnect_exc
        return self._disconnect_return

    def link_state(self, *, require_present: bool = False) -> LinkState:
        self.calls.append("link_state")
        if not self._link_states:
            return LinkState.UNKNOWN
        nxt = self._link_states.pop(0) if len(self._link_states) > 1 else self._link_states[0]
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


def _make_client(bt_manager: Any, *, initial_connected: bool = True) -> SendspinClient:
    cl = SendspinClient.__new__(SendspinClient)
    cl.player_name = "TestSpeaker"
    cl._safe_id = "testspeaker"
    cl.player_id = "player-test-630"
    cl.bt_manager = bt_manager
    cl.bt_management_enabled = True
    cl._daemon_proc = None
    cl.status = {"bluetooth_connected": initial_connected, "bt_management_enabled": True}
    cl._status_lock = threading.Lock()
    cl._playback_health = PlaybackHealthMonitor()
    cl._timing_history = []
    cl.idle_mode = "default"
    cl.idle_disconnect_minutes = 0
    cl.power_save_delay_minutes = 1
    cl._sink_monitor = None
    cl._air_sensor_sub = None
    cl._bt_management_seq = 0
    cl._bt_release_lock = threading.Lock()
    cl.is_running = lambda: False  # type: ignore[method-assign]
    cl._build_status_events = lambda prev, curr, upd: []  # type: ignore[method-assign]
    cl.sync_air_subscription = lambda: None  # type: ignore[method-assign]
    return cl


def test_release_busy_adapter_reports_adapter_busy_without_clearing_link(monkeypatch):
    bt = _ScriptedBtManager(link_states=[LinkState.CONNECTED], connected=True)
    cl = _make_client(bt, initial_connected=True)
    monkeypatch.setattr("sendspin_bridge.bridge.client._BT_RELEASE_LEASE_TIMEOUT_S", 0.01)

    held = bt.adapter_handle.try_lease("pair")
    try:
        result = cl.set_bt_management_enabled(False, verify_timeout=0.05, verify_interval=0.01)
    finally:
        held.release()

    assert result is not None
    assert result.outcome is BtReleaseOutcome.ADAPTER_BUSY
    assert result.command_ok is None
    assert result.verified_link_state is None
    assert "pair" in (result.command_error or "")
    assert bt.calls == []
    assert cl.bt_management_enabled is False
    # Physical connection state must remain intact when we could not drop or verify the link.
    assert cl.status["bluetooth_connected"] is True
    assert bt.connected is True


def test_release_disconnect_false_with_connected_true_reports_still_connected():
    bt = _ScriptedBtManager(
        disconnect_return=False,
        last_disconnect_error="Failed to disconnect device: Disconnected (0x0e)",
        link_states=[LinkState.CONNECTED],
        connected=True,
    )
    cl = _make_client(bt, initial_connected=True)

    result = cl.set_bt_management_enabled(False, verify_timeout=0.02, verify_interval=0.005)

    assert result is not None
    assert result.outcome is BtReleaseOutcome.STILL_CONNECTED
    assert result.command_ok is False
    assert result.command_error == "Failed to disconnect device: Disconnected (0x0e)"
    assert result.verified_link_state == "connected"
    assert cl.status["bluetooth_connected"] is True
    assert cl.status["bt_release_result"]["outcome"] == "still_connected"


def test_release_exception_with_explicit_disconnect_preserves_both_error_and_link_down():
    bt = _ScriptedBtManager(
        disconnect_exc=RuntimeError("org.bluez.Error.NotConnected"),
        link_states=[LinkState.DISCONNECTED],
        connected=True,
    )
    cl = _make_client(bt, initial_connected=True)

    result = cl.set_bt_management_enabled(False, verify_timeout=0.02, verify_interval=0.005)

    assert result is not None
    assert result.outcome is BtReleaseOutcome.DISCONNECTED
    assert result.command_ok is False
    assert "NotConnected" in (result.command_error or "")
    assert result.verified_link_state == "disconnected"
    assert cl.status["bluetooth_connected"] is False
    assert bt.applied_states == [False]


def test_release_exception_with_unknown_link_reports_unknown_and_preserves_error():
    bt = _ScriptedBtManager(
        disconnect_exc=RuntimeError("D-Bus timeout"),
        link_states=[LinkState.UNKNOWN],
        connected=True,
    )
    cl = _make_client(bt, initial_connected=True)

    result = cl.set_bt_management_enabled(False, verify_timeout=0.02, verify_interval=0.005)

    assert result is not None
    assert result.outcome is BtReleaseOutcome.UNKNOWN
    assert result.command_ok is False
    assert result.command_error == "D-Bus timeout"
    assert result.verified_link_state == "unknown"
    assert cl.status["bluetooth_connected"] is True


def test_release_unavailable_controller_yields_unknown_never_disconnected():
    class _UnavailableBluez:
        def device_info(self, mac, adapter=Adapter.DEFAULT):
            return DeviceInfo(mac=mac, present=False, fields={}, raw=(), outcome=Outcome.OK)

    handle = AdapterHandle(bluez=_UnavailableBluez())
    # Regular reconnect check sees absent object as disconnected, whereas strict
    # verification requires an explicit current reading and yields UNKNOWN.
    assert handle.link_state("AA:BB:CC:DD:EE:FF") is LinkState.DISCONNECTED
    assert handle.link_state("AA:BB:CC:DD:EE:FF", require_present=True) is LinkState.UNKNOWN

    bt = _ScriptedBtManager(disconnect_return=True, link_states=[LinkState.UNKNOWN], connected=True)
    bt.adapter_handle = handle
    cl = _make_client(bt, initial_connected=True)

    result = cl.set_bt_management_enabled(False, verify_timeout=0.02, verify_interval=0.005)

    assert result is not None
    assert result.outcome is BtReleaseOutcome.UNKNOWN
    assert result.verified_link_state == "unknown"
    assert cl.status["bluetooth_connected"] is True


def test_manager_dbus_probe_treats_missing_connected_property_as_unknown():
    mgr = BluetoothManager.__new__(BluetoothManager)
    mgr.mac_address = "AA:BB:CC:DD:EE:FF"
    mgr.connected = True
    mgr._dbus_path_override = "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF"

    dev = BluetoothDevice(DeviceAddress.parse("AA:BB:CC:DD:EE:FF"), controller="hci0")
    # Missing Connected property must yield connected_known=False -> probe returns None -> UNKNOWN.
    dev.state_blocking = lambda: SimpleNamespace(  # type: ignore[method-assign]
        connected=False,
        connected_known=False,
        object_path="/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF",
    )
    mgr._device = dev
    mgr._adapter_handle = AdapterHandle(
        link_probe=mgr._dbus_link_probe,
        bluez=SimpleNamespace(
            device_info=lambda _mac, _adapter=Adapter.DEFAULT: DeviceInfo(
                mac=_mac, present=True, fields={}, raw=(), outcome=Outcome.TIMEOUT
            )
        ),
    )

    assert mgr.link_state(require_present=True) is LinkState.UNKNOWN


def test_release_delayed_disconnect_polls_within_deadline_and_confirms():
    bt = _ScriptedBtManager(
        disconnect_return=True,
        link_states=[LinkState.CONNECTED, LinkState.CONNECTED, LinkState.DISCONNECTED],
        connected=True,
    )
    cl = _make_client(bt, initial_connected=True)

    result = cl.set_bt_management_enabled(False, verify_timeout=0.2, verify_interval=0.005)

    assert result is not None
    assert result.outcome is BtReleaseOutcome.DISCONNECTED
    assert result.command_ok is True
    assert result.verified_link_state == "disconnected"
    assert bt.calls == ["disconnect", "link_state", "link_state", "link_state"]
    assert cl.status["bluetooth_connected"] is False


def test_release_link_comes_back_immediately_or_via_properties_changed():
    # (a) disconnect returns True, but verify probe sees speaker reconnected immediately.
    bt = _ScriptedBtManager(disconnect_return=True, link_states=[LinkState.CONNECTED], connected=True)
    cl = _make_client(bt, initial_connected=True)

    result = cl.set_bt_management_enabled(False, verify_timeout=0.02, verify_interval=0.005)
    assert result is not None
    assert result.outcome is BtReleaseOutcome.STILL_CONNECTED
    assert cl.status["bluetooth_connected"] is True

    # (b) release succeeded initially, then BlueZ PropertiesChanged reports Connected=True while released.
    bt2 = _ScriptedBtManager(disconnect_return=True, link_states=[LinkState.DISCONNECTED], connected=True)
    cl2 = _make_client(bt2, initial_connected=True)
    events: list[str] = []
    cl2._publish_bt_release_internal_event = lambda ev, _p: events.append(ev)  # type: ignore[method-assign]

    res2 = cl2.set_bt_management_enabled(False, verify_timeout=0.02, verify_interval=0.005)
    assert res2 is not None and res2.outcome is BtReleaseOutcome.DISCONNECTED

    cl2._update_status({"bluetooth_connected": True})
    assert cl2.status["bt_release_result"]["outcome"] == "still_connected"
    assert cl2.status["bt_release_result"]["verified_link_state"] == "connected"
    assert cl2.status["bt_release_result"]["operation_id"] == res2.operation_id
    assert "bt-release-updated" in events


def test_late_release_result_from_earlier_request_cannot_overwrite_reclaim_or_newer_release():
    entered_lease = threading.Event()
    unblock_first = threading.Event()
    results: list[Any] = []

    class _BlockingBtManager(_ScriptedBtManager):
        def disconnect_device(self, *, update_connected_state: bool = True) -> bool:
            if len(self.calls) == 0:
                self.calls.append("disconnect-1")
                entered_lease.set()
                unblock_first.wait(timeout=2.0)
                return True
            self.calls.append("disconnect-2")
            return False

    bt = _BlockingBtManager(link_states=[LinkState.DISCONNECTED], connected=True)
    cl = _make_client(bt, initial_connected=True)

    # First release starts and blocks inside disconnect.
    t1 = threading.Thread(
        target=lambda: results.append(cl.set_bt_management_enabled(False, verify_timeout=0.01, verify_interval=0.005))
    )
    t1.start()
    assert entered_lease.wait(timeout=2.0)

    # Reclaim arrives while first release is still running: must clear release result.
    cl.set_bt_management_enabled(True)
    assert cl.bt_management_enabled is True
    assert cl.status["bt_release_result"] is None

    # Allow first release to finish late — its result must be discarded.
    unblock_first.set()
    t1.join(timeout=2.0)

    assert results == [None]
    assert cl.bt_management_enabled is True
    assert cl.status["bt_release_result"] is None
    assert cl.status["bluetooth_connected"] is True
    assert bt.applied_states == []
