"""Long-lived API bearer tokens used by the HA custom_component.

Tokens are minted at ``POST /api/auth/tokens``; the plain value is
returned **once** and never persisted.

The plaintext has the shape ``"{token_id}.{secret}"`` — the id is a
non-secret handle that lets lookup resolve the exact record in O(1)
instead of scanning every stored hash.  Because the ``secret`` is 256
bits of CSPRNG output, a single SHA-256 is sufficient (a stretching KDF
buys nothing against a random secret and previously turned every bearer
request into a 600k-iteration PBKDF2 scan — a CPU-exhaustion DoS vector).

Storage shape (under ``config["AUTH_TOKENS"]``)::

    [
        {
            "id": "abc123...",        # short random hex, == plaintext prefix
            "label": "ha-custom-component",
            "token_hash": "v2:sha256_hex",
            "created": "2026-04-28T12:00:00+00:00",
            "last_used": "2026-04-28T12:34:56+00:00" | null
        },
        ...
    ]

Legacy ``v1:`` (PBKDF2) hashes are **invalidated** on upgrade: they never
verify and are pruned on the next write, so deployed integrations re-pair
once.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sendspin_bridge.config import load_config

logger = logging.getLogger(__name__)

UTC = timezone.utc

_TOKEN_BYTES = 32  # 256 bits of secret
# Only rewrite ``last_used`` when the recorded value is older than this, so
# a polling HA integration doesn't rewrite config.json on every request.
_LAST_USED_THROTTLE_S = 600
VALID_MCP_PROFILES: frozenset[str] = frozenset({"disabled", "read_only", "control", "troubleshoot"})


def normalize_mcp_profile(profile: object, *, default: str = "disabled") -> str:
    """Return a valid MCP profile string, failing closed to *default* when unset or unknown."""
    raw = str(profile or "").strip().lower()
    if raw in VALID_MCP_PROFILES:
        return raw
    return default


# ---------------------------------------------------------------------------
# Token primitives
# ---------------------------------------------------------------------------


def mint_token() -> tuple[str, str]:
    """Generate a fresh ``(plain_token, token_id)`` pair.

    ``plain_token`` is ``"{token_id}.{secret}"``; the caller stores it in
    HA.  The embedded id lets :func:`find_matching_token` resolve the record
    directly, and the UI uses it to list / revoke without touching the hash.
    """
    token_id = secrets.token_hex(8)
    secret = secrets.token_urlsafe(_TOKEN_BYTES)
    return f"{token_id}.{secret}", token_id


def hash_token(plain: str) -> str:
    """Return ``v2:sha256_hex`` for the given plaintext token."""
    digest = hashlib.sha256(plain.encode()).hexdigest()
    return f"v2:{digest}"


def _token_id_of(plain: str) -> str:
    """Extract the non-secret id prefix from a plaintext token."""
    return plain.split(".", 1)[0]


def verify_token(plain: str, stored: str) -> bool:
    """Constant-time verify against a ``v2:`` hash.

    Legacy ``v1:`` hashes always return False (invalidated on upgrade).
    """
    try:
        if not stored.startswith("v2:"):
            return False
        expected = stored[3:]
        candidate = hashlib.sha256(plain.encode()).hexdigest()
        return hmac.compare_digest(candidate, expected)
    except (ValueError, TypeError, AttributeError):
        return False


# ---------------------------------------------------------------------------
# Storage helpers (config.json round-trips)
# ---------------------------------------------------------------------------


@dataclass
class TokenRecord:
    id: str
    label: str
    created: str
    last_used: str | None = None
    token_hash: str = ""
    mcp_profile: str = "disabled"

    def to_public_dict(self) -> dict[str, Any]:
        """Public representation — ``token_hash`` and plaintext NEVER leak."""
        return {
            "id": self.id,
            "label": self.label,
            "created": self.created,
            "last_used": self.last_used,
            "mcp_profile": self.mcp_profile,
        }


def _record_from_dict(tok: dict[str, Any]) -> TokenRecord:
    return TokenRecord(
        id=str(tok.get("id") or ""),
        label=str(tok.get("label") or ""),
        created=str(tok.get("created") or ""),
        last_used=tok.get("last_used"),
        token_hash="",  # never expose
        mcp_profile=normalize_mcp_profile(tok.get("mcp_profile")),
    )


def _is_current_format(tok: Any) -> bool:
    """True for a well-formed v2 record; False for legacy/invalid entries."""
    return isinstance(tok, dict) and str(tok.get("token_hash") or "").startswith("v2:")


def _load_tokens() -> list[dict[str, Any]]:
    config = load_config()
    return list(config.get("AUTH_TOKENS") or [])


def _save_tokens(tokens: list[dict[str, Any]]) -> None:
    """Persist ``AUTH_TOKENS`` without disturbing the other keys.

    This used to carry its own read-modify-write, including a temp file that
    was not cleaned up if the write failed part-way.  The store owns that
    now, so there is one implementation of it.
    """
    from sendspin_bridge.config import CONFIG_FILE as _live_config_file
    from sendspin_bridge.config.store import ConfigStore

    def _set_tokens(config: dict) -> None:
        config["AUTH_TOKENS"] = list(tokens)

    ConfigStore(_live_config_file).mutate(_set_tokens)


def _now_iso() -> str:
    return datetime.now(tz=UTC).isoformat()


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def issue_token(label: str, *, mcp_profile: str = "disabled") -> tuple[str, TokenRecord]:
    """Mint a new token and persist its hash.

    Returns ``(plain_token, record)``.  The plaintext is the caller's only
    chance to see this token — the bridge keeps only the hash.
    """
    normalized_profile = str(mcp_profile or "").strip().lower()
    if normalized_profile not in VALID_MCP_PROFILES:
        raise ValueError(f"Unsupported MCP profile: {mcp_profile!r}")
    label = (label or "unnamed").strip()[:64]
    plain, token_id = mint_token()
    record = TokenRecord(
        id=token_id,
        label=label,
        created=_now_iso(),
        last_used=None,
        token_hash=hash_token(plain),
        mcp_profile=normalized_profile,
    )
    # Prune any invalidated legacy (v1) records on this write.
    tokens = [t for t in _load_tokens() if _is_current_format(t)]
    tokens.append(
        {
            "id": record.id,
            "label": record.label,
            "created": record.created,
            "last_used": record.last_used,
            "token_hash": record.token_hash,
            "mcp_profile": record.mcp_profile,
        }
    )
    _save_tokens(tokens)
    return plain, record


def list_tokens() -> list[TokenRecord]:
    """Public list (no plaintext, no hashes)."""
    out: list[TokenRecord] = []
    for tok in _load_tokens():
        if not _is_current_format(tok):
            continue  # legacy/invalidated tokens are not shown
        out.append(_record_from_dict(tok))
    return out


def update_token_mcp_profile(token_id: str, mcp_profile: str) -> TokenRecord | None:
    """Update ``mcp_profile`` on an existing v2 token, returning the updated record or None."""
    normalized_profile = str(mcp_profile or "").strip().lower()
    if normalized_profile not in VALID_MCP_PROFILES:
        raise ValueError(f"Unsupported MCP profile: {mcp_profile!r}")
    target = (token_id or "").strip()
    if not target:
        return None
    tokens = _load_tokens()
    for idx, tok in enumerate(tokens):
        if _is_current_format(tok) and str(tok.get("id") or "") == target:
            updated = dict(tok)
            updated["mcp_profile"] = normalized_profile
            tokens[idx] = updated
            _save_tokens(tokens)
            return _record_from_dict(updated)
    return None


def revoke_tokens_by_label(label: str) -> int:
    """Delete all tokens matching *label* exactly. Returns the number of removed tokens."""
    target = (label or "").strip()
    if not target:
        return 0
    tokens = _load_tokens()
    kept = [t for t in tokens if not (isinstance(t, dict) and str(t.get("label") or "") == target)]
    removed = len(tokens) - len(kept)
    if removed > 0:
        _save_tokens(kept)
    return removed


def rotate_labeled_token(label: str, *, mcp_profile: str) -> tuple[str, TokenRecord]:
    """Atomically replace any existing tokens with *label* and issue a fresh token."""
    normalized_profile = str(mcp_profile or "").strip().lower()
    if normalized_profile not in VALID_MCP_PROFILES:
        raise ValueError(f"Unsupported MCP profile: {mcp_profile!r}")
    clean_label = (label or "unnamed").strip()[:64]
    plain, token_id = mint_token()
    record = TokenRecord(
        id=token_id,
        label=clean_label,
        created=_now_iso(),
        last_used=None,
        token_hash=hash_token(plain),
        mcp_profile=normalized_profile,
    )
    tokens = [t for t in _load_tokens() if _is_current_format(t) and str(t.get("label") or "") != clean_label]
    tokens.append(
        {
            "id": record.id,
            "label": record.label,
            "created": record.created,
            "last_used": record.last_used,
            "token_hash": record.token_hash,
            "mcp_profile": record.mcp_profile,
        }
    )
    _save_tokens(tokens)
    return plain, record


def revoke_token(token_id: str) -> bool:
    """Delete a token by ID.  Returns True iff one was removed."""
    target = (token_id or "").strip()
    if not target:
        return False
    tokens = _load_tokens()
    new_tokens = [t for t in tokens if isinstance(t, dict) and str(t.get("id") or "") != target]
    if len(new_tokens) == len(tokens):
        return False
    _save_tokens(new_tokens)
    return True


def find_matching_token(plain: str) -> TokenRecord | None:
    """Resolve a presented plaintext token against stored hashes.

    Returns the matching record (with the hash redacted from the public
    representation, but ``id`` populated) or ``None`` if no match.  Bumps
    ``last_used`` as a side effect on a match.
    """
    candidate = (plain or "").strip()
    if not candidate:
        return None

    # O(1): the plaintext carries its own id, so resolve the single record
    # directly and verify only that one hash — no scan over every token.
    token_id = _token_id_of(candidate)
    tokens = _load_tokens()
    matched_index: int | None = None
    matched_record: TokenRecord | None = None
    for idx, tok in enumerate(tokens):
        if not _is_current_format(tok):
            continue
        if str(tok.get("id") or "") != token_id:
            continue
        if verify_token(candidate, str(tok.get("token_hash") or "")):
            matched_index = idx
            matched_record = _record_from_dict(tok)
        break

    if matched_record is None or matched_index is None:
        return None

    # Update last_used, but throttled: a polling integration must not rewrite
    # config.json on every request (flash/SD wear on Pi/HAOS targets).
    if _last_used_is_stale(tokens[matched_index].get("last_used")):
        try:
            tokens[matched_index]["last_used"] = _now_iso()
            _save_tokens(tokens)
        except Exception as exc:  # pragma: no cover
            logger.debug("Failed to persist last_used for token %s: %s", matched_record.id, exc)

    return matched_record


def _last_used_is_stale(last_used: Any) -> bool:
    """True if ``last_used`` is absent or older than the throttle window."""
    if not last_used:
        return True
    try:
        prev = datetime.fromisoformat(str(last_used))
    except (ValueError, TypeError):
        return True
    if prev.tzinfo is None:
        prev = prev.replace(tzinfo=UTC)
    return (datetime.now(tz=UTC) - prev).total_seconds() >= _LAST_USED_THROTTLE_S


def extract_bearer(headers) -> str | None:
    """Pull a bearer token out of an ``Authorization`` header dict-like."""
    auth = headers.get("Authorization") if hasattr(headers, "get") else None
    if not auth:
        return None
    parts = auth.split(" ", 1)
    if len(parts) != 2:
        return None
    scheme, token = parts
    if scheme.lower() != "bearer":
        return None
    return token.strip() or None


__all__ = [
    "VALID_MCP_PROFILES",
    "TokenRecord",
    "extract_bearer",
    "find_matching_token",
    "hash_token",
    "issue_token",
    "list_tokens",
    "normalize_mcp_profile",
    "revoke_token",
    "revoke_tokens_by_label",
    "rotate_labeled_token",
    "update_token_mcp_profile",
    "verify_token",
]
