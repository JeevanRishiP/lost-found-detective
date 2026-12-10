"""Agent audit trace schemas."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import AgentActionStatus, AgentName, MatchStatus


class AgentEventRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    match_id: str | None = None
    item_id: str | None = None
    agent: AgentName
    action: str
    status: AgentActionStatus
    latency_ms: int = Field(ge=0)
    summary: str
    created_at: datetime


class AgentTraceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    match_id: str
    match_status: MatchStatus
    events: list[AgentEventRecord]
