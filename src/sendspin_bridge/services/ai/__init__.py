"""AI assistant context collectors and prompt builders."""

from sendspin_bridge.services.ai.entity_context import (
    ENTITY_KINDS,
    MAX_CONTEXT_BYTES,
    EntityContextBundle,
    EntityRef,
    build_assistant_prompt,
    build_entity_context,
    extract_secret_values,
    render_context_markdown,
)

__all__ = [
    "ENTITY_KINDS",
    "MAX_CONTEXT_BYTES",
    "EntityContextBundle",
    "EntityRef",
    "build_assistant_prompt",
    "build_entity_context",
    "extract_secret_values",
    "render_context_markdown",
]
