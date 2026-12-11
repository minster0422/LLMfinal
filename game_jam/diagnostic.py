"""Budgeted two-agent diagnostic runner for the new Game Jam protocol."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .collaboration import AgentAction, CollaborationEnvironment, WorkAction
from .llm_protocol import build_observation, build_prompt, parse_decision


@dataclass(frozen=True)
class ProviderResponse:
    text: str
    input_tokens: int
    output_tokens: int

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


class DecisionProvider(Protocol):
    def estimate_input_tokens(self, prompt: str) -> int: ...

    def generate(self, *, agent_id: str, round_no: int, prompt: str) -> ProviderResponse: ...


@dataclass(frozen=True)
class BudgetPolicy:
    max_calls: int
    max_total_tokens: int
    max_output_tokens_per_call: int

    @classmethod
    def equal_calls(cls, *, agents: int, rounds: int, max_total_tokens: int, max_output_tokens_per_call: int) -> "BudgetPolicy":
        return cls(agents * rounds, max_total_tokens, max_output_tokens_per_call)


@dataclass(frozen=True)
class DiagnosticCall:
    round_no: int
    agent_id: str
    input_tokens: int
    output_tokens: int
    format_valid: bool
    recovered_from_fence: bool
    parse_error: str | None
    execution_valid: bool
    execution_error: str | None


@dataclass(frozen=True)
class DiagnosticResult:
    environment: CollaborationEnvironment
    calls: tuple[DiagnosticCall, ...]
    stopped_reason: str
    total_tokens: int

    @property
    def format_failures(self) -> int:
        return sum(not call.format_valid for call in self.calls)

    @property
    def execution_failures(self) -> int:
        return sum(not call.execution_valid for call in self.calls)


def run_two_agent_diagnostic(
    provider: DecisionProvider,
    *,
    mission: dict,
    rounds: int,
    budget: BudgetPolicy,
    agent_ids: tuple[str, str] = ("agent-a", "agent-b"),
) -> DiagnosticResult:
    if budget.max_calls != len(agent_ids) * rounds:
        raise ValueError("diagnostic max_calls must equal agents * rounds")
    env = CollaborationEnvironment(agent_ids)
    calls: list[DiagnosticCall] = []
    memories = {agent_id: "" for agent_id in agent_ids}
    total_tokens = 0
    stopped_reason = "round_limit"

    for round_no in range(1, rounds + 1):
        round_actions: list[AgentAction] = []
        for agent_id in agent_ids:
            if len(calls) >= budget.max_calls:
                stopped_reason = "call_budget"
                return DiagnosticResult(env, tuple(calls), stopped_reason, total_tokens)
            observation = build_observation(
                env,
                agent_id=agent_id,
                round_no=round_no,
                round_limit=rounds,
                mission=mission,
                private_memory=memories[agent_id],
            )
            prompt = build_prompt(observation)
            estimated_input = provider.estimate_input_tokens(prompt)
            if total_tokens + estimated_input + budget.max_output_tokens_per_call > budget.max_total_tokens:
                stopped_reason = "token_budget"
                return DiagnosticResult(env, tuple(calls), stopped_reason, total_tokens)
            response = provider.generate(agent_id=agent_id, round_no=round_no, prompt=prompt)
            if response.output_tokens > budget.max_output_tokens_per_call:
                stopped_reason = "per_call_output_budget"
                return DiagnosticResult(env, tuple(calls), stopped_reason, total_tokens)
            if total_tokens + response.total_tokens > budget.max_total_tokens:
                stopped_reason = "token_budget"
                return DiagnosticResult(env, tuple(calls), stopped_reason, total_tokens)
            total_tokens += response.total_tokens
            parsed = parse_decision(response.text)
            execution_valid = True
            execution_error = None
            if parsed.valid and parsed.decision is not None:
                action = parsed.decision.to_action()
            else:
                action = AgentAction(work_action=WorkAction("inspect", target="format_failure"))
            try:
                env.apply_action(round_no, agent_id, action)
            except ValueError as error:
                execution_valid = False
                execution_error = str(error)
                action = AgentAction(work_action=WorkAction("inspect", target="execution_failure"))
                env.apply_action(round_no, agent_id, action)
            else:
                if parsed.valid and parsed.decision is not None:
                    memories[agent_id] = parsed.decision.state_summary
            calls.append(
                DiagnosticCall(
                    round_no,
                    agent_id,
                    response.input_tokens,
                    response.output_tokens,
                    parsed.valid,
                    parsed.recovered_from_fence,
                    parsed.error,
                    execution_valid,
                    execution_error,
                )
            )
            round_actions.append(action)
        if all(action.work_action.type == "pass" for action in round_actions):
            stopped_reason = "voluntary_exit"
            break
    return DiagnosticResult(env, tuple(calls), stopped_reason, total_tokens)


class ScriptedDecisionProvider:
    """Deterministic test double; never use its output as experiment evidence."""

    def __init__(self, responses: dict[tuple[int, str], str], *, tokens_per_call: tuple[int, int] = (120, 80)):
        self.responses = responses
        self.tokens_per_call = tokens_per_call

    def estimate_input_tokens(self, prompt: str) -> int:
        del prompt
        return self.tokens_per_call[0]

    def generate(self, *, agent_id: str, round_no: int, prompt: str) -> ProviderResponse:
        del prompt
        return ProviderResponse(self.responses[(round_no, agent_id)], *self.tokens_per_call)
