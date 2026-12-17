"""Typed outcome and result contract for Bluetooth adapter release operations (#630)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class BtReleaseOutcome(str, Enum):
    """Tri-state+busy lifecycle outcome of releasing Bluetooth management."""

    IN_PROGRESS = "in_progress"
    DISCONNECTED = "disconnected"
    STILL_CONNECTED = "still_connected"
    ADAPTER_BUSY = "adapter_busy"
    UNKNOWN = "unknown"


TERMINAL_RELEASE_OUTCOMES: frozenset[BtReleaseOutcome] = frozenset(
    {
        BtReleaseOutcome.DISCONNECTED,
        BtReleaseOutcome.STILL_CONNECTED,
        BtReleaseOutcome.ADAPTER_BUSY,
        BtReleaseOutcome.UNKNOWN,
    }
)


@dataclass(frozen=True, slots=True)
class BtReleaseResult:
    """Operation-scoped outcome of a single BT adapter release attempt."""

    operation_id: str
    outcome: BtReleaseOutcome
    command_ok: bool | None = None
    command_error: str | None = None
    verified_link_state: str | None = None
    started_at: str | None = None
    completed_at: str | None = None
    released_by: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize into a plain JSON-safe dictionary."""
        return {
            "operation_id": self.operation_id,
            "outcome": self.outcome.value,
            "command_ok": self.command_ok,
            "command_error": self.command_error,
            "verified_link_state": self.verified_link_state,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "released_by": self.released_by,
        }
