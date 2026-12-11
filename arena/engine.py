from __future__ import annotations

from dataclasses import dataclass
import random

from .models import AgentDecision, AgentState, ArenaEvent, RoundTask
from .providers import ArenaProvider


DEFAULT_TASKS = (
    RoundTask(
        "핵심 사실 정리",
        "주어진 자료에서 의사결정에 필요한 핵심 사실을 찾아 정리한다.",
        0.35,
    ),
    RoundTask(
        "수치 분석",
        "자료의 수치를 계산하고 서로 모순되는 부분이 없는지 확인한다.",
        0.62,
    ),
    RoundTask(
        "대안 비교",
        "가능한 대안을 비교하고 선택 기준과 근거를 제시한다.",
        0.74,
    ),
    RoundTask(
        "최종 제안 검증",
        "초안을 작성한 뒤 빠진 근거와 오류를 찾아 최종 결과를 보완한다.",
        0.88,
    ),
)


@dataclass(frozen=True)
class ArenaConfig:
    mission: str
    agent_count: int = 4
    rounds: int = 4
    communication_enabled: bool = True
    seed: int = 42


@dataclass
class ArenaResult:
    config: ArenaConfig
    agents: list[AgentState]
    events: list[ArenaEvent]
    tasks: list[RoundTask]
    judge_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return sum(agent.tokens for agent in self.agents) + self.judge_tokens

    @property
    def collaboration_count(self) -> int:
        return sum(1 for event in self.events if event.target is not None)

    @property
    def mean_quality(self) -> float:
        values = [value for agent in self.agents for value in agent.quality_history]
        return sum(values) / len(values) if values else 0.0


def _agent_names(count: int) -> list[str]:
    base = ["Ari", "Bori", "Coda", "Duri", "Ena", "Faro"]
    return base[:count]


def _pick_target(rng: random.Random, agents: list[AgentState], actor: AgentState) -> AgentState:
    candidates = [agent for agent in agents if agent.name != actor.name]
    # 이전까지 높은 품질을 보인 상대를 조금 더 자주 선택한다.
    weights = [1.0 + (sum(a.quality_history) / len(a.quality_history) if a.quality_history else 0.0) for a in candidates]
    return rng.choices(candidates, weights=weights, k=1)[0]


def run_demo_experiment(config: ArenaConfig) -> ArenaResult:
    """Run a reproducible UI prototype.

    This engine intentionally uses a seeded policy rather than an LLM. It exists
    to validate the experiment flow and visualization before connecting a real
    provider. The UI labels this distinction explicitly.
    """

    rng = random.Random(config.seed)
    agents = [AgentState(name=name) for name in _agent_names(config.agent_count)]
    tasks = [DEFAULT_TASKS[index % len(DEFAULT_TASKS)] for index in range(config.rounds)]
    events: list[ArenaEvent] = []

    for round_index, task in enumerate(tasks, start=1):
        for turn_index, agent in enumerate(agents, start=1):
            # 복잡할수록 도움을 요청할 유인이 커지지만, 협업은 확정되지 않는다.
            collaboration_probability = max(0.0, min(0.78, task.complexity - 0.22))
            collaborates = config.communication_enabled and rng.random() < collaboration_probability
            target = _pick_target(rng, agents, agent) if collaborates else None

            if target is None:
                action = "solve"
                detail = f"'{task.title}'을 혼자 해결하기로 결정했습니다."
                token_use = rng.randint(520, 820)
                collaboration_bonus = 0.0
            else:
                action = rng.choice(["ask", "delegate", "verify", "share"])
                action_text = {
                    "ask": "해결 방법에 대한 의견을 요청했습니다",
                    "delegate": "일부 분석을 맡겼습니다",
                    "verify": "결과 검증을 요청했습니다",
                    "share": "중간 결과를 공유했습니다",
                }[action]
                detail = f"{target.name}에게 {action_text}."
                token_use = rng.randint(760, 1120)
                collaboration_bonus = rng.uniform(0.06, 0.17)
                agent.collaborations += 1

            base_quality = rng.uniform(0.58, 0.82)
            difficulty_penalty = task.complexity * rng.uniform(0.12, 0.28)
            quality = max(0.0, min(1.0, base_quality - difficulty_penalty + collaboration_bonus))
            score_delta = quality * 100 - token_use / 120

            agent.tokens += token_use
            agent.score += score_delta
            agent.quality_history.append(quality * 100)
            agent.score_history.append(agent.score)
            events.append(
                ArenaEvent(
                    round_no=round_index,
                    turn_no=turn_index,
                    actor=agent.name,
                    action=action,
                    target=target.name if target else None,
                    detail=detail,
                    tokens=token_use,
                    score_delta=score_delta,
                )
            )

    return ArenaResult(config=config, agents=agents, events=events, tasks=tasks)


def run_llm_experiment(config: ArenaConfig, provider: ArenaProvider) -> ArenaResult:
    """Run the experiment with actual model decisions and model-based scoring."""

    agents = [AgentState(name=name) for name in _agent_names(config.agent_count)]
    tasks = [DEFAULT_TASKS[index % len(DEFAULT_TASKS)] for index in range(config.rounds)]
    events: list[ArenaEvent] = []
    public_history: list[str] = []
    own_histories: dict[str, list[str]] = {agent.name: [] for agent in agents}
    judge_tokens = 0

    for round_index, task in enumerate(tasks, start=1):
        decisions: dict[str, AgentDecision] = {}
        round_history: list[str] = []

        for agent in agents:
            decision = provider.decide(
                agent_name=agent.name,
                agent_names=[item.name for item in agents],
                mission=config.mission,
                task=task,
                communication_enabled=config.communication_enabled,
                public_history=public_history + round_history,
                own_history=own_histories[agent.name],
            )
            decisions[agent.name] = decision
            target_text = f" -> {decision.target}" if decision.target else ""
            summary = f"{agent.name}{target_text} [{decision.action}]: {decision.message}"
            round_history.append(summary)
            own_histories[agent.name].append(
                f"라운드 {round_index} {decision.action}: {decision.answer[:300]}"
            )

        scores, round_judge_tokens = provider.score_round(
            mission=config.mission,
            task=task,
            decisions=decisions,
        )
        judge_tokens += round_judge_tokens

        for turn_index, agent in enumerate(agents, start=1):
            decision = decisions[agent.name]
            quality = scores.get(agent.name, 0.0)
            score_delta = quality - decision.tokens / 120
            agent.tokens += decision.tokens
            agent.score += score_delta
            agent.quality_history.append(quality)
            agent.score_history.append(agent.score)
            if decision.target:
                agent.collaborations += 1
            events.append(
                ArenaEvent(
                    round_no=round_index,
                    turn_no=turn_index,
                    actor=agent.name,
                    action=decision.action,
                    target=decision.target,
                    detail=decision.message,
                    tokens=decision.tokens,
                    score_delta=score_delta,
                )
            )
        public_history.extend(round_history)

    return ArenaResult(
        config=config,
        agents=agents,
        events=events,
        tasks=tasks,
        judge_tokens=judge_tokens,
    )

