"""
Observation-related Pydantic models for KATO API
"""

from typing import Annotated, Any

from pydantic import BaseModel, Field

from kato.config.session_config import MAX_VECTOR_DIMENSION

# One embedding: 1 to MAX_VECTOR_DIMENSION numbers. An empty or larger vector
# can never be stored in Qdrant, so it is refused with the request's other
# fields (422) and never reaches the node, whose dimension it would set.
Vector = Annotated[list[float], Field(min_length=1, max_length=MAX_VECTOR_DIMENSION)]


class ObservationData(BaseModel):
    """Input data for observations"""
    strings: list[str] = Field(default_factory=list, description="String symbols to observe")
    vectors: list[Vector] = Field(
        default_factory=list,
        description=f"Vector embeddings, each of 1 to {MAX_VECTOR_DIMENSION} dimensions; "
                    "the first vector sent to a node sets its dimension")
    emotives: dict[str, float] = Field(default_factory=dict, description="Emotional values")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Pattern metadata (stored as unique string lists)")


class ObservationResult(BaseModel):
    """Result of an observation"""
    status: str = Field(..., description="Status of the operation")
    session_id: str | None = Field(None, description="Session ID")
    processor_id: str | None = Field(None, description="Processor ID for v1 compatibility")
    stm_length: int | None = Field(None, description="Current STM length")
    time: int = Field(..., description="Session time counter")
    unique_id: str | None = Field(None, description="Unique observation ID")
    auto_learned_pattern: str | None = Field(None, description="Auto-learned pattern name if any")
    auto_learn_refused_pattern: str | None = Field(
        None,
        description=(
            "Set when auto-learn fired on a pattern retired on this node: the name "
            "of that pattern. Nothing was learned; the STM moved on as stm_mode says."
        ),
    )
    vector_search: dict[str, Any] | None = Field(
        None,
        description="Request-local vector search results when explicitly enabled",
    )


class STMResponse(BaseModel):
    """Short-term memory response"""
    stm: list[list[str]] = Field(..., description="Current STM state")
    session_id: str | None = Field(None, description="Session ID")
    length: int | None = Field(None, description="Number of events in STM")


class ObservationDataItem(ObservationData):
    unique_id: str | None = None

class ObservationSequenceRequest(BaseModel):
    """Request for processing multiple observations in sequence"""
    observations: list[ObservationDataItem] = Field(..., description="List of observations to process")
    learn_after_each: bool = Field(default=False, description="Whether to learn after each observation")
    learn_at_end: bool = Field(default=False, description="Whether to learn from final STM state")
    clear_stm_between: bool = Field(default=False, description="Whether to clear STM between each observation")




class ObservationSequenceResult(BaseModel):
    """Result of processing an observation sequence"""
    status: str = Field(..., description="Status of the sequence operation")
    processor_id: str = Field(..., description="Processor ID that handled the sequence")
    observations_processed: int = Field(..., description="Number of observations processed")
    initial_stm_length: int = Field(..., description="STM length before processing")
    final_stm_length: int = Field(..., description="STM length after processing")
    results: list[dict[str, Any]] = Field(..., description="Individual observation results")
    auto_learned_patterns: list[str] = Field(default_factory=list, description="Patterns learned during auto-learning")
    auto_learn_refused_patterns: list[str] = Field(
        default_factory=list,
        description="Retired patterns that auto-learn fired on and did not learn, in order",
    )
    final_learned_pattern: str | None = Field(None, description="Pattern learned from final STM state")
    isolated: bool = Field(..., description="Whether isolation was used")
