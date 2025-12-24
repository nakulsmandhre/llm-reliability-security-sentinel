from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


Mode = Literal["normal", "slow", "error", "token_spike", "cost_spike", "prompt_injection", "pii_leak"]


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=20000)
    mode: Mode = "normal"


class ChatResponse(BaseModel):
    request_id: str
    mode_triggered: Mode
    signals: list[str]
    model: str
    provider: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    output: str


class WebhookPayload(BaseModel):
    monitor_id: int | None = None
    alert_id: int | None = None
    title: str | None = None
    message: str | None = None
    url: str | None = None
    status: str | None = None
    tags: list[str] | None = None
    timeframe: str | None = None
    query: str | None = None

