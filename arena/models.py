from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


Action = Literal["solve", "ask", "share", "delegate", "verify"]


@dataclass(frozen=True)
class ArenaEvent:
    round_no: int
    turn_no: int
    actor: str
    action: Action
    detail: str
    target: str | None = None
    tokens: int = 0
    score_delta: float = 0.0


@dataclass
class AgentState:
    name: str
    score: float = 0.0
    tokens: int = 0
    collaborations: int = 0
    quality_history: list[float] = field(default_factory=list)
    score_history: list[float] = field(default_factory=list)


@dataclass(frozen=True)
class RoundTask:
    title: str
    description: str
    complexity: float


@dataclass(frozen=True)
class AgentDecision:
    action: Action
    target: str | None
    message: str
    answer: str
    tokens: int


