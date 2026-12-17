"""MCP Streamable HTTP ASGI transport built on ``mcp.server.mcpserver.MCPServer``."""

from __future__ import annotations

import contextlib
import contextvars
import json
from collections.abc import AsyncIterator, Callable
from typing import Any

import anyio
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.datastructures import URLPath
from starlette.requests import HTTPConnection
from starlette.routing import BaseRoute, Match, NoMatchFound, get_route_path
from starlette.types import ASGIApp, Receive, Scope, Send

from sendspin_bridge.api.auth import auth_settings, is_cross_site
from sendspin_bridge.application import diagnostics as diag_uc
from sendspin_bridge.application import mcp as mcp_uc
from sendspin_bridge.application.errors import UseCaseError
from sendspin_bridge.config import get_runtime_version

_AUDIT_CTX: contextvars.ContextVar[tuple[str, str]] = contextvars.ContextVar(
    "sendspin_mcp_audit_ctx",
    default=("anonymous", "read_only"),
)

_INSTRUCTIONS = (
    "You are inspecting or operating a Sendspin Bluetooth Bridge instance that connects Music Assistant "
    "players to Bluetooth speakers and PulseAudio/PipeWire sinks. Always call read-only tools first "
    "(bridge_status, speaker_detail, diagnostics_summary, troubleshoot_analyze, tail_logs) before changing "
    "settings or reconnecting speakers."
)

_READ_ONLY_HINT = ToolAnnotations(
    read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)
_CONTROL_MUTATION_HINT = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False
)
_CONTROL_IDEMPOTENT_HINT = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)


def _audit_wrapper(tool_name: str, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    actor, profile = _AUDIT_CTX.get()
    try:
        res = fn(*args, **kwargs)
    except UseCaseError as exc:
        mcp_uc.audit_mcp_call(actor=actor, profile=profile, tool=tool_name, outcome=f"error:{exc.code}")
        raise ToolError(f"{exc.code}: {exc.detail}") from exc
    except Exception:
        mcp_uc.audit_mcp_call(actor=actor, profile=profile, tool=tool_name, outcome="error:internal_error")
        raise
    mcp_uc.audit_mcp_call(actor=actor, profile=profile, tool=tool_name, outcome="ok")
    return res


def _register_read_only_tools(server: MCPServer) -> None:
    @server.tool(
        name="bridge_status",
        description="Get bridge health, Music Assistant connection, and summary status of all speakers.",
        annotations=_READ_ONLY_HINT,
        structured_output=True,
    )
    async def bridge_status() -> dict[str, Any]:
        return await anyio.to_thread.run_sync(_audit_wrapper, "bridge_status", mcp_uc.tool_bridge_status)

    @server.tool(
        name="speaker_detail",
        description="Get detailed Bluetooth, audio sink, timing, and event telemetry for one speaker by id or name.",
        annotations=_READ_ONLY_HINT,
        structured_output=True,
    )
    async def speaker_detail(speaker: str) -> dict[str, Any]:
        return await anyio.to_thread.run_sync(_audit_wrapper, "speaker_detail", mcp_uc.tool_speaker_detail, speaker)

    @server.tool(
        name="diagnostics_summary",
        description="Get preflight checks, active recovery issues, guidance status, and latency recommendations.",
        annotations=_READ_ONLY_HINT,
        structured_output=True,
    )
    async def diagnostics_summary() -> dict[str, Any]:
        return await anyio.to_thread.run_sync(_audit_wrapper, "diagnostics_summary", mcp_uc.tool_diagnostics_summary)

    @server.tool(
        name="troubleshoot_analyze",
        description=(
            "Analyze a symptom (all, dropouts, out_of_sync, silent, disconnects, not_found, volume) "
            "for the bridge or a specific speaker."
        ),
        annotations=_READ_ONLY_HINT,
        structured_output=True,
    )
    async def troubleshoot_analyze(symptom: str = "all", speaker: str | None = None) -> dict[str, Any]:
        return await anyio.to_thread.run_sync(
            _audit_wrapper, "troubleshoot_analyze", mcp_uc.tool_troubleshoot_analyze, symptom, speaker
        )

    @server.tool(
        name="tail_logs",
        description="Read sanitized, byte-bounded recent bridge logs filtered by optional level or substring.",
        annotations=_READ_ONLY_HINT,
        structured_output=True,
    )
    async def tail_logs(lines: int = 100, level: str | None = None, search: str | None = None) -> dict[str, Any]:
        return await anyio.to_thread.run_sync(_audit_wrapper, "tail_logs", mcp_uc.tool_tail_logs, lines, level, search)

    @server.tool(
        name="recovery_timeline",
        description="Read recent speaker connect/disconnect and error timeline entries.",
        annotations=_READ_ONLY_HINT,
        structured_output=True,
    )
    async def recovery_timeline(limit: int = 30) -> dict[str, Any]:
        return await anyio.to_thread.run_sync(_audit_wrapper, "recovery_timeline", mcp_uc.tool_recovery_timeline, limit)

    @server.tool(
        name="run_safe_check",
        description="Re-run a safe diagnostic probe: bluetooth, audio, runtime_access, or sendspin_connection.",
        annotations=_READ_ONLY_HINT,
        structured_output=True,
    )
    async def run_safe_check(check_key: str, speaker: str | None = None) -> dict[str, Any]:
        return await anyio.to_thread.run_sync(
            _audit_wrapper, "run_safe_check", mcp_uc.tool_run_safe_check, check_key, speaker
        )

    @server.tool(
        name="hardware_entity_detail",
        description=(
            "Inspect one Bluetooth or audio hardware entity "
            "(kind: bt_controller, bt_device, audio_card, audio_sink, or audio_source) with relations."
        ),
        annotations=_READ_ONLY_HINT,
        structured_output=True,
    )
    async def hardware_entity_detail(kind: str, entity_id: str) -> dict[str, Any]:
        return await anyio.to_thread.run_sync(
            _audit_wrapper, "hardware_entity_detail", mcp_uc.tool_hardware_entity_detail, kind, entity_id
        )

    @server.tool(
        name="sync_group_detail",
        description="Inspect Music Assistant sync groups or one specific group by id or name.",
        annotations=_READ_ONLY_HINT,
        structured_output=True,
    )
    async def sync_group_detail(group_id: str | None = None) -> dict[str, Any]:
        return await anyio.to_thread.run_sync(
            _audit_wrapper, "sync_group_detail", mcp_uc.tool_sync_group_detail, group_id
        )

    @server.tool(
        name="setting_info",
        description="Inspect a bridge setting key (or section:<id>) with redacted value, default, and restart scope.",
        annotations=_READ_ONLY_HINT,
        structured_output=True,
    )
    async def setting_info(key: str) -> dict[str, Any]:
        return await anyio.to_thread.run_sync(_audit_wrapper, "setting_info", mcp_uc.tool_setting_info, key)


def _register_control_tools(server: MCPServer) -> None:
    @server.tool(
        name="speaker_volume",
        description="Set volume (0-100) and/or mute state on a speaker by id or name.",
        annotations=_CONTROL_IDEMPOTENT_HINT,
        structured_output=True,
    )
    async def speaker_volume(speaker: str, level: int | None = None, muted: bool | None = None) -> dict[str, Any]:
        return await anyio.to_thread.run_sync(
            _audit_wrapper, "speaker_volume", mcp_uc.tool_speaker_volume, speaker, level, muted
        )

    @server.tool(
        name="speaker_reconnect",
        description="Trigger an asynchronous Bluetooth reconnect job for a speaker (inspect result with get_job).",
        annotations=_CONTROL_MUTATION_HINT,
        structured_output=True,
    )
    async def speaker_reconnect(speaker: str) -> dict[str, Any]:
        return await anyio.to_thread.run_sync(
            _audit_wrapper, "speaker_reconnect", mcp_uc.tool_speaker_reconnect, speaker
        )

    @server.tool(
        name="speaker_standby",
        description="Put a speaker into standby (standby=true) or wake it (standby=false).",
        annotations=_CONTROL_IDEMPOTENT_HINT,
        structured_output=True,
    )
    async def speaker_standby(speaker: str, standby: bool) -> dict[str, Any]:
        return await anyio.to_thread.run_sync(
            _audit_wrapper, "speaker_standby", mcp_uc.tool_speaker_standby, speaker, standby
        )

    @server.tool(
        name="speaker_management",
        description="Reclaim (enabled=true) or release (enabled=false) Bluetooth ownership for a speaker.",
        annotations=_CONTROL_IDEMPOTENT_HINT,
        structured_output=True,
    )
    async def speaker_management(speaker: str, enabled: bool) -> dict[str, Any]:
        return await anyio.to_thread.run_sync(
            _audit_wrapper, "speaker_management", mcp_uc.tool_speaker_management, speaker, enabled
        )

    @server.tool(
        name="speaker_set_enabled",
        description="Enable or disable a configured speaker on the bridge.",
        annotations=_CONTROL_IDEMPOTENT_HINT,
        structured_output=True,
    )
    async def speaker_set_enabled(speaker: str, enabled: bool) -> dict[str, Any]:
        return await anyio.to_thread.run_sync(
            _audit_wrapper, "speaker_set_enabled", mcp_uc.tool_speaker_set_enabled, speaker, enabled
        )

    @server.tool(
        name="get_job",
        description="Check the status and result of a background bridge job returned by speaker_reconnect.",
        annotations=_READ_ONLY_HINT,
        structured_output=True,
    )
    async def get_job(job_id: str) -> dict[str, Any]:
        return await anyio.to_thread.run_sync(_audit_wrapper, "get_job", mcp_uc.tool_get_job, job_id)


def _register_troubleshoot_tools(server: MCPServer) -> None:
    @server.tool(
        name="apply_troubleshoot_settings",
        description=(
            "Apply validated, whitelisted bridge or speaker settings (prefer_sbc, PULSE_LATENCY_MSEC, "
            "static_delay_ms, allow_call_mode, volume_controller, idle_disconnect_minutes, VOLUME_VIA_MA)."
        ),
        annotations=_CONTROL_MUTATION_HINT,
        structured_output=True,
    )
    async def apply_troubleshoot_settings(
        changes: list[dict[str, Any]],
        speaker: str | None = None,
    ) -> dict[str, Any]:
        return await anyio.to_thread.run_sync(
            _audit_wrapper,
            "apply_troubleshoot_settings",
            mcp_uc.tool_apply_troubleshoot_settings,
            changes,
            speaker,
        )


def _register_resources_and_prompts(server: MCPServer) -> None:
    @server.resource("bridge://status", name="Bridge Status", mime_type="application/json")
    async def res_status() -> str:
        data = await anyio.to_thread.run_sync(mcp_uc.tool_bridge_status)
        return json.dumps(data, indent=2, default=str)

    @server.resource("bridge://diagnostics", name="Bridge Diagnostics", mime_type="application/json")
    async def res_diagnostics() -> str:
        data = await anyio.to_thread.run_sync(mcp_uc.tool_diagnostics_summary)
        return json.dumps(data, indent=2, default=str)

    @server.resource("bridge://speakers", name="Configured Speakers", mime_type="application/json")
    async def res_speakers() -> str:
        data = await anyio.to_thread.run_sync(diag_uc.status_payload)
        return json.dumps(data.get("devices") or [], indent=2, default=str)

    @server.prompt(name="diagnose_dropouts", description="Playbook for investigating Bluetooth audio dropouts.")
    def prompt_dropouts(speaker: str = "") -> str:
        return mcp_uc.render_diagnostic_prompt("diagnose_dropouts", speaker)

    @server.prompt(name="diagnose_out_of_sync", description="Playbook for investigating multi-room sync drift.")
    def prompt_sync(speaker: str = "") -> str:
        return mcp_uc.render_diagnostic_prompt("diagnose_out_of_sync", speaker)

    @server.prompt(name="diagnose_no_sound", description="Playbook for investigating a silent connected speaker.")
    def prompt_silent(speaker: str = "") -> str:
        return mcp_uc.render_diagnostic_prompt("diagnose_no_sound", speaker)


def _build_profile_server(profile: str) -> MCPServer:
    server = MCPServer(
        name="Sendspin Bluetooth Bridge",
        version=get_runtime_version(),
        instructions=_INSTRUCTIONS,
    )
    _register_read_only_tools(server)
    if profile in ("control", "troubleshoot"):
        _register_control_tools(server)
    if profile == "troubleshoot":
        _register_troubleshoot_tools(server)
    _register_resources_and_prompts(server)
    return server


async def _send_json_error(
    send: Send,
    *,
    status: int,
    code: str,
    detail: str,
    headers: list[tuple[bytes, bytes]] | None = None,
) -> None:
    body = json.dumps({"code": code, "detail": detail}).encode("utf-8")
    resp_headers: list[tuple[bytes, bytes]] = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode("ascii")),
    ]
    if headers:
        resp_headers.extend(headers)
    await send({"type": "http.response.start", "status": status, "headers": resp_headers})
    await send({"type": "http.response.body", "body": body})


class McpMount:
    """Holds per-profile ``MCPServer`` apps, their lifespans, and the authenticating ASGI gate."""

    def __init__(self) -> None:
        self._servers: dict[str, MCPServer] = {p: _build_profile_server(p) for p in mcp_uc.MCP_PROFILES}
        # Disable SDK's 127.0.0.1-only Host check; our bridge serves LAN, Docker, and HA proxies.
        security = TransportSecuritySettings(enable_dns_rebinding_protection=False)
        self._apps: dict[str, ASGIApp] = {
            profile: server.streamable_http_app(
                streamable_http_path="/",
                json_response=True,
                stateless_http=True,
                transport_security=security,
            )
            for profile, server in self._servers.items()
        }

    @contextlib.asynccontextmanager
    async def lifespan(self) -> AsyncIterator[None]:
        async with contextlib.AsyncExitStack() as stack:
            for server in self._servers.values():
                await stack.enter_async_context(server.session_manager.run())
            yield

    async def asgi_app(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return

        if not mcp_uc.is_mcp_enabled():
            await _send_json_error(send, status=404, code="mcp_disabled", detail="MCP server is disabled.")
            return

        conn = HTTPConnection(scope)
        if conn.headers.get("Origin") and is_cross_site(conn):
            await _send_json_error(send, status=403, code="cross_site", detail="Cross-site Origin refused.")
            return

        auth_header = conn.headers.get("Authorization")
        if auth_header:
            valid, actor, profile = mcp_uc.verify_mcp_bearer(auth_header)
            if not valid:
                await _send_json_error(
                    send,
                    status=401,
                    code="unauthorized",
                    detail="Invalid bearer token.",
                    headers=[(b"www-authenticate", b'Bearer realm="Sendspin Bluetooth Bridge"')],
                )
                return
            if profile == "disabled" or profile not in self._apps:
                mcp_uc.audit_mcp_call(actor=actor or "bearer", profile=profile, tool="*", outcome="denied:disabled")
                await _send_json_error(
                    send,
                    status=403,
                    code="mcp_profile_disabled",
                    detail="This token is not granted MCP access.",
                )
                return
            resolved_actor = actor or "bearer"
            resolved_profile = profile
        else:
            settings = auth_settings(conn)
            if settings.enabled:
                await _send_json_error(
                    send,
                    status=401,
                    code="unauthorized",
                    detail="Bearer authentication required for MCP.",
                    headers=[(b"www-authenticate", b'Bearer realm="Sendspin Bluetooth Bridge"')],
                )
                return
            # Standalone auth-off mode allows read-only observation without a token, never mutations.
            resolved_actor = "anonymous"
            resolved_profile = "read_only"

        sub_scope = dict(scope)
        sub_scope["root_path"] = ""
        sub_scope["path"] = "/"
        sub_scope["raw_path"] = b"/"
        token_reset = _AUDIT_CTX.set((resolved_actor, resolved_profile))
        try:
            await self._apps[resolved_profile](sub_scope, receive, send)
        finally:
            _AUDIT_CTX.reset(token_reset)

    def route(self, path: str = "/mcp") -> BaseRoute:
        """Return a Starlette route matching both ``/mcp`` and ``/mcp/`` without 307 redirects."""
        clean = "/" + path.strip("/")
        return _DirectMcpRoute((clean, f"{clean}/"), self.asgi_app)


class _DirectMcpRoute(BaseRoute):
    """Exact-path ASGI route so POST /mcp never triggers Starlette Mount's 307 trailing-slash redirect."""

    def __init__(self, paths: tuple[str, ...], app: ASGIApp) -> None:
        self._paths = paths
        self._app = app

    def matches(self, scope: Scope) -> tuple[Match, Scope]:
        if scope["type"] != "http":
            return Match.NONE, {}
        path = get_route_path(scope)
        if path in self._paths:
            return Match.FULL, {"endpoint": self._app}
        return Match.NONE, {}

    def url_path_for(self, name: str, /, **path_params: Any) -> URLPath:
        if name == "mcp" and not path_params:
            return URLPath(path=self._paths[0], protocol="http")
        raise NoMatchFound(name, path_params)

    async def handle(self, scope: Scope, receive: Receive, send: Send) -> None:
        await self._app(scope, receive, send)


def build_mcp_mount() -> McpMount:
    """Create the mounted MCP server bundle and ASGI dispatcher."""
    return McpMount()
