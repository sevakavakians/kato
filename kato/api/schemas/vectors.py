"""Vector endpoint models."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, model_validator

from kato.config.session_config import MAX_VECTOR_DIMENSION
from kato.searches.vector_reader import MAX_VECTORS_PER_RESPONSE


class VectorSearchRequest(BaseModel):
    """The nearest learned vectors to `vector`: at least one of `limit` and `max_distance`."""
    model_config = ConfigDict(extra='forbid')

    vector: Annotated[list[FiniteFloat], Field(min_length=1, max_length=MAX_VECTOR_DIMENSION)] = Field(
        ..., description="The vector to compare with. It is not stored and enters no STM")
    limit: int | None = Field(None, ge=1, le=MAX_VECTORS_PER_RESPONSE, strict=True,
                              description="How many nearest vectors to return at most")
    max_distance: FiniteFloat | None = Field(
        None, ge=0, description="Return only vectors at this distance or nearer: in the vectors' own units for "
                                "euclidean and manhattan, 1 - cosine similarity (0 to 2) for cosine; "
                                "refused for dot, which is not a distance")
    exact: bool = Field(False, description="Compare with every vector instead of letting Qdrant use its approximate "
                                           "index. Always so when limit is left out")
    include_values: bool = Field(False, description="Return each vector's values")

    @model_validator(mode='after')
    def _bounded(self):
        if self.limit is None and self.max_distance is None:
            raise ValueError('give limit, max_distance or both')
        return self


class VectorRecord(BaseModel):
    name: str = Field(..., description="VCTR| and the SHA-1 of the vector's shape and float64 values")
    values: list[float] | None = Field(None, description="Left out unless asked for")
    dimension: int | None = Field(None, description="Given with values")
    precision: Literal['float64', 'float32'] | None = Field(
        None, description="float64: exactly the values that were observed, checked against the name. "
                          "float32: as Qdrant keeps them, for a vector learned before KATO stored the exact ones")
    normalized: bool | None = Field(None, description="True when values were scaled to unit length "
                                                      "(cosine metric with float32 precision)")


class VectorResponse(BaseModel):
    vector: VectorRecord
    state: Literal['learned', 'observed'] = Field(
        ..., description="learned: compared with observations. observed: waiting for a learn, and not yet compared")
    node_id: str


class VectorCountResponse(BaseModel):
    vector_count: int
    node_id: str


class VectorListResponse(BaseModel):
    vectors: list[VectorRecord]
    next_cursor: str | None = Field(..., description="Pass as cursor for the next page; null on the last one")
    node_id: str


class VectorMatch(VectorRecord):
    rank: int
    score: float = Field(..., description="The vector store's own score, as in an observation's diagnostics")
    distance: float | None = Field(..., description="Comparable with max_distance; null for the dot metric")


class VectorSearchResponse(BaseModel):
    matches: list[VectorMatch]
    metric: str
    exact: bool = Field(..., description="Whether every vector was compared")
    truncated: bool = Field(..., description="True when more vectors lie within max_distance than were returned")
    node_id: str
