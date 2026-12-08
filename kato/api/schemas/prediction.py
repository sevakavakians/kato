"""
Prediction-related Pydantic models for KATO API
"""

from typing import Optional

from pydantic import BaseModel, Field


class LearnResult(BaseModel):
    """Result of learning operation"""
    status: str = Field(..., description="Status of the learning operation (learned/insufficient_data)")
    pattern_name: str = Field(..., description="Name of the learned pattern (empty if not learned)")
    session_id: Optional[str] = Field(None, description="Session ID")
    processor_id: Optional[str] = Field(None, description="Processor ID for v1 compatibility")
    message: Optional[str] = Field(None, description="Human-readable message")
    replayed: bool = Field(
        False,
        description=(
            "True when this request finished an earlier learn of the same STM whose "
            "session save had failed; the pattern was not learned a second time"
        ),
    )


class FinalizeTrainingResult(BaseModel):
    """Result of finalize-training operation"""
    status: str = Field(..., description="Status of the operation (completed)")
    patterns_processed: int = Field(..., description="Number of patterns with pre-computed metrics")
    time_ms: float = Field(..., description="Time taken in milliseconds")
    session_id: Optional[str] = Field(None, description="Session ID")
    node_id: Optional[str] = Field(None, description="Node ID that was finalized")
    message: Optional[str] = Field(None, description="Human-readable message")


class PredictionsResponse(BaseModel):
    """Predictions response"""
    predictions: list[dict] = Field(default_factory=list, description="List of predictions")
    future_potentials: Optional[list[dict]] = Field(
        None,
        description="Probability of each next event the candidates propose, most probable first; with ends_here they add up to 1"
    )
    chance_posterior: Optional[float] = Field(
        None,
        description=(
            "Probability that no learned pattern explains the STM better than chance: what the "
            "bayesian_posterior values of every candidate leave over. Null when no prediction was computed."
        )
    )
    ends_here: Optional[float] = Field(
        None,
        description=(
            "Probability that no event follows the STM: the share of the candidates' weight held by "
            "patterns that end where the observation ends. With the probabilities in future_potentials "
            "it adds up to 1. Null when there is no candidate."
        )
    )
    session_id: Optional[str] = Field(None, description="Session ID")
    processor_id: Optional[str] = Field(None, description="Processor ID for v1 compatibility")
    count: int = Field(..., description="Number of predictions")
    time: Optional[int] = Field(None, description="Time counter")
    unique_id: Optional[str] = Field(None, description="Unique ID if provided")
