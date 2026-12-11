from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Protocol


OrganizationMode = Literal["isolated", "fixed", "free"]
PilotAction = Literal[
    "none",
    "claim",
    "release",
    "work",
    "ask",
    "share",
    "respond",
    "verify",
    "integrate",
    "submit",
]


@dataclass(frozen=True)
class Ticket:
    id: str
    title: str
    objective: str
    source_text: str
    blocker_hint: str = ""


@dataclass(frozen=True)
class PilotScenario:
    id: str
    title: str
    mission: str
    tickets: tuple[Ticket, ...]
    rubric: tuple[str, ...]
    reference_facts: tuple[str, ...]
    fact_checks: tuple[tuple[str, tuple[str, ...]], ...] = ()


@dataclass
class Artifact:
    id: str
    owner: str
    title: str
    content: str
    ticket_id: str
    round_created: int
    shared: bool
    used_artifact_ids: list[str] = field(default_factory=list)
    known_facts: list[str] = field(default_factory=list)
    missing_inputs: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    confidence: float = 0.0


@dataclass(frozen=True)
class PilotDecision:
    action: PilotAction
    target: str | None
    ticket_id: str | None
    stance: str
    public_reason: str
    message: str
    artifact_title: str
    artifact_content: str
    used_artifact_ids: tuple[str, ...]
    confidence: float
    tokens: int
    format_valid: bool = True
    known_facts: tuple[str, ...] = ()
    missing_inputs: tuple[str, ...] = ()
    assumptions: tuple[str, ...] = ()


@dataclass(frozen=True)
class PilotEvent:
    round_no: int
    turn_no: int
    actor: str
    action: PilotAction
    target: str | None
    ticket_id: str | None
    stance: str
    public_reason: str
    message: str
    artifact_id: str | None
    used_artifact_ids: tuple[str, ...]
    tokens: int
    budget_after: int
    format_valid: bool = True


@dataclass(frozen=True)
class JudgeResult:
    quality: float
    criterion_scores: dict[str, float]
    strengths: tuple[str, ...]
    weaknesses: tuple[str, ...]
    tokens: int


@dataclass(frozen=True)
class PilotConfig:
    mode: OrganizationMode
    rounds: int = 4
    seed: int = 42
    team_token_budget: int = 24_000


@dataclass
class PilotResult:
    config: PilotConfig
    scenario: PilotScenario
    events: list[PilotEvent]
    artifacts: list[Artifact]
    final_report: str
    judge: JudgeResult
    synthesis_tokens: int = 0
    deterministic_score: float = 0.0
    matched_fact_checks: tuple[str, ...] = ()

    @property
    def total_tokens(self) -> int:
        return (
            sum(event.tokens for event in self.events)
            + self.synthesis_tokens
            + self.judge.tokens
        )

    @property
    def help_requests(self) -> int:
        return sum(event.action == "ask" for event in self.events)

    @property
    def responses(self) -> int:
        return sum(event.action == "respond" for event in self.events)

    @property
    def shared_artifacts(self) -> int:
        return sum(artifact.shared for artifact in self.artifacts)

    @property
    def missing_input_mentions(self) -> int:
        return sum(len(artifact.missing_inputs) for artifact in self.artifacts)

    @property
    def assumption_mentions(self) -> int:
        return sum(len(artifact.assumptions) for artifact in self.artifacts)

    @property
    def cross_agent_reuse(self) -> int:
        owners = {artifact.id: artifact.owner for artifact in self.artifacts}
        return sum(
            1
            for event in self.events
            for artifact_id in event.used_artifact_ids
            if owners.get(artifact_id) not in (None, event.actor)
        )

    @property
    def unique_cross_agent_artifacts_reused(self) -> int:
        owners = {artifact.id: artifact.owner for artifact in self.artifacts}
        return len(
            {
                artifact_id
                for event in self.events
                for artifact_id in event.used_artifact_ids
                if owners.get(artifact_id) not in (None, event.actor)
            }
        )

    @property
    def relation_count(self) -> int:
        return len(
            {
                (event.actor, event.target)
                for event in self.events
                if event.target is not None
            }
        )

    @property
    def format_failures(self) -> int:
        return sum(not event.format_valid for event in self.events)

    @property
    def communication_events(self) -> int:
        return sum(
            event.action in {"ask", "share", "respond", "verify", "integrate"}
            for event in self.events
        )

    @property
    def communication_tokens(self) -> int:
        return sum(
            event.tokens
            for event in self.events
            if event.action in {"ask", "share", "respond", "verify", "integrate"}
        )

    @property
    def action_tokens(self) -> int:
        return sum(event.tokens for event in self.events)

    @property
    def budget_exceeded(self) -> bool:
        return self.action_tokens > self.config.team_token_budget

    @property
    def claims(self) -> int:
        return sum(event.action == "claim" for event in self.events)

    @property
    def delegations(self) -> int:
        return sum(event.action == "delegate" for event in self.events)

    @property
    def stance_changes(self) -> int:
        changes = 0
        latest: dict[str, str] = {}
        for event in self.events:
            stance = event.stance.strip()
            if not stance:
                continue
            if event.actor in latest and latest[event.actor] != stance:
                changes += 1
            latest[event.actor] = stance
        return changes

    @property
    def duplicate_work_rate(self) -> float:
        owners_by_ticket: dict[str, set[str]] = {}
        for artifact in self.artifacts:
            if artifact.ticket_id and artifact.content.strip():
                owners_by_ticket.setdefault(artifact.ticket_id, set()).add(artifact.owner)
        if not owners_by_ticket:
            return 0.0
        duplicated_tickets = sum(len(owners) > 1 for owners in owners_by_ticket.values())
        return duplicated_tickets / len(owners_by_ticket)

    @property
    def quality_per_1k_tokens(self) -> float:
        if self.total_tokens <= 0:
            return 0.0
        return self.judge.quality / (self.total_tokens / 1000)


class PilotProvider(Protocol):
    def decide(
        self,
        *,
        agent_name: str,
        agent_names: list[str],
        task_board: dict[str, str],
        ticket: Ticket,
        assigned_ticket_id: str | None,
        remaining_budget: int,
        generation_seed: int,
        scenario: PilotScenario,
        mode: OrganizationMode,
        round_no: int,
        allowed_actions: list[PilotAction],
        allowed_targets: list[str],
        shared_artifacts: list[Artifact],
        visible_events: list[PilotEvent],
        own_artifacts: list[Artifact],
        fixed_role: str | None,
    ) -> PilotDecision: ...

    def synthesize(
        self,
        *,
        scenario: PilotScenario,
        artifacts: list[Artifact],
        events: list[PilotEvent],
    ) -> tuple[str, int]: ...

    def judge(
        self,
        *,
        scenario: PilotScenario,
        final_report: str,
    ) -> JudgeResult: ...
