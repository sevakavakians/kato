"""
Session-related Pydantic models for KATO API
"""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from kato.config.settings import SESSION_TTL_MAX


class CreateSessionRequest(BaseModel):
    """Request to create a new session"""
    node_id: str = Field(..., description="Node identifier (required for processor isolation)")
    metadata: dict[str, Any] | None = Field(default_factory=dict, description="Session metadata")
    ttl_seconds: int | None = Field(
        None, ge=1, le=SESSION_TTL_MAX,
        description="Session TTL in seconds (uses the server's SESSION_TTL if not specified)")
    config: dict[str, Any] | None = Field(None, description="Initial session configuration (optional)")


class SessionResponse(BaseModel):
    """Session creation/info response"""
    session_id: str = Field(..., description="Unique session identifier")
    node_id: str = Field(..., description="Associated node ID")
    created_at: datetime = Field(..., description="Session creation time")
    expires_at: datetime = Field(..., description="Session expiration time")
    ttl_seconds: int = Field(..., description="Session TTL in seconds")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Session metadata")
    session_config: dict[str, Any] = Field(default_factory=dict, description="Session configuration")
    ignored_config_keys: list[str] = Field(
        default_factory=list,
        description="Keys of the request's config that are not configuration fields; not applied")


class PatternBatchRequest(BaseModel):
    """A bounded batch of pattern IDs, accepted with or without the PTRN| prefix.

    Validation is strict here rather than deeper in the stack. The storage layer
    requires a 40-character lowercase SHA1 before a name can reach statement text,
    and a retirement is a durable tombstone: an unvalidated id becomes a permanent
    entry naming a pattern that cannot exist, which nothing would ever match and
    which would otherwise be indistinguishable from a real retirement. Rejecting
    at the edge turns that into a 422 the caller can act on.
    """
    pattern_ids: list[str] = Field(..., min_length=1, max_length=1000)

    @field_validator('pattern_ids')
    @classmethod
    def validate_pattern_ids(cls, pattern_ids: list[str]) -> list[str]:
        from kato.storage.identifiers import is_valid_pattern_name, strip_pattern_prefix

        cleaned: list[str] = []
        invalid: list[str] = []
        for value in pattern_ids:
            if not isinstance(value, str):
                invalid.append(repr(value))
                continue
            candidate = value.strip()
            bare = strip_pattern_prefix(candidate)
            if not is_valid_pattern_name(bare):
                invalid.append(value)
                continue
            # Store the stripped form: whitespace would otherwise be preserved in
            # the tombstone and never match the pattern it was meant to name.
            cleaned.append(candidate)

        if invalid:
            shown = ', '.join(repr(v) for v in invalid[:5])
            more = f" (and {len(invalid) - 5} more)" if len(invalid) > 5 else ""
            raise ValueError(
                f"pattern IDs must be a 40-character SHA1 hex digest, optionally "
                f"prefixed with 'PTRN|'. Rejected: {shown}{more}"
            )
        return cleaned


class RetirePatternsResponse(BaseModel):
    """Result of retiring a batch.

    retired and already_retired are reported separately so a caller can tell a
    change from a no-op; retirement is idempotent.
    """
    status: str
    session_id: str
    node_id: str
    requested: int
    retired: list[str] = Field(default_factory=list)
    already_retired: list[str] = Field(default_factory=list)


class UnRetirePatternsResponse(BaseModel):
    """Result of removing tombstones."""
    status: str
    session_id: str
    node_id: str
    requested: int
    un_retired: list[str] = Field(default_factory=list)
    not_retired: list[str] = Field(default_factory=list)


class PurgePatternsRequest(BaseModel):
    """Which retired patterns to erase. Omitting pattern_ids purges them all.

    Separate from PatternBatchRequest because the list is genuinely optional here:
    the common operational case is "finish erasing everything already retired",
    and requiring the caller to enumerate it would mean first reading the registry
    just to hand it straight back.

    Ids are validated the same way, by delegating to that validator -- a purge
    reaches ALTER ... DELETE statement text, so the SHA1 shape is a hard
    requirement, not a courtesy.
    """
    pattern_ids: list[str] | None = Field(
        default=None, max_length=1000,
        description="Retired pattern IDs to purge. Omit to purge every retired pattern."
    )
    max_patterns: int = Field(
        default=1000, ge=1, le=10000,
        description="Upper bound on one call, so a large backlog cannot hold the request open."
    )

    @field_validator('pattern_ids')
    @classmethod
    def validate_pattern_ids(cls, pattern_ids: list[str] | None) -> list[str] | None:
        if pattern_ids is None:
            return None
        if not pattern_ids:
            raise ValueError(
                "pattern_ids must not be empty; omit the field entirely to purge "
                "every retired pattern"
            )
        return PatternBatchRequest.validate_pattern_ids(pattern_ids)


class PurgePatternsResponse(BaseModel):
    """Result of a purge.

    'partial' is a success for the patterns in `purged` and a per-id explanation
    for those in `failed`; purge is resumable, so re-issuing the call retries the
    failures. `remaining` counts retired patterns still awaiting a purge, which is
    how a caller drives a backlog to zero.
    """
    status: str
    session_id: str
    node_id: str
    purged: list[str] = Field(default_factory=list)
    failed: dict[str, str] = Field(default_factory=dict)
    remaining: int = 0


class NodeConfigRequest(BaseModel):
    """Set the node's own configuration: only the fields sent change.

    These values shape what the node stores, so every session of the node uses
    them and no session can set them for itself. null resets a field to its
    default.

    - max_persistence: how many emotive entries each pattern keeps (1-100,
      default 5). A session's `persistence` reads at most this many.
    - sort_symbols: sort the symbols within each observed event (default true).
      Event order is part of a pattern's name, so a change makes later learns
      of the same events new patterns. Character-level matching compares
      events as observed: a node it is used on sets false.
    - vector_event_mode: the symbols of a vector event, the observed vector
      and its nearest stored vectors (neighbors_plus_self, the default) or the
      observed vector alone (self_only).
    - vector_search_limit: how many nearest stored vectors a vector event
      takes (1-100, default 3). They are part of the learned pattern's name.
    """
    model_config = ConfigDict(extra='forbid')

    max_persistence: int | None = Field(None, ge=1, le=100, strict=True,
                                        description="Emotives window maximum (1-100), null for 5")
    sort_symbols: bool | None = Field(None, strict=True,
                                      description="Sort symbols within each event, null for true")
    vector_event_mode: Literal['neighbors_plus_self', 'self_only'] | None = Field(
        None, description="Symbols of a vector event, null for neighbors_plus_self")
    vector_search_limit: int | None = Field(None, ge=1, le=100, strict=True,
                                            description="Nearest vectors per vector event (1-100), null for 3")


class NodeConfigResponse(BaseModel):
    """The node's configuration in effect and, per field, where it comes from."""
    status: str
    session_id: str
    node_id: str
    max_persistence: int
    sort_symbols: bool
    vector_event_mode: str
    vector_search_limit: int
    sources: dict[str, str] = Field(
        ..., description="Field -> 'node' when the node set it, 'default' when it uses the default")
