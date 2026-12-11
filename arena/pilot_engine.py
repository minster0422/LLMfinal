from __future__ import annotations

import random
from collections.abc import Callable

from .pilot_models import (
    Artifact,
    OrganizationMode,
    PilotAction,
    PilotConfig,
    PilotEvent,
    PilotProvider,
    PilotResult,
    PilotScenario,
)
from .pilot_scenario import AGENT_NAMES, FIXED_ROLES, MEAL_LAUNCH_SCENARIO


def _allowed_actions(
    mode: OrganizationMode,
    agent: str,
    assigned_ticket_id: str | None,
    round_no: int,
    rounds: int,
) -> list[PilotAction]:
    if mode == "isolated":
        return ["submit"] if round_no == rounds else ["none"]

    if mode == "fixed":
        if agent == "Duri":
            if round_no == 1:
                return ["none", "ask"]
            if round_no == rounds:
                return ["submit", "integrate", "none"]
            return ["none", "ask", "verify", "integrate"]
        if round_no == 1:
            return ["none"]
        if round_no == rounds:
            return ["submit", "share", "respond", "none"]
        return ["none", "share", "respond"]

    if assigned_ticket_id is None:
        actions: list[PilotAction] = ["claim"]
        if round_no == rounds:
            actions.append("submit")
        return actions
    if round_no == 1:
        return ["none", "ask", "share", "delegate", "release"]
    if round_no == rounds:
        return [
            "submit", "none", "ask", "share", "respond", "verify", "delegate",
            "release", "integrate",
        ]
    return ["none", "ask", "share", "respond", "verify", "delegate", "release", "integrate"]


def _allowed_targets(mode: OrganizationMode, agent: str) -> list[str]:
    if mode == "isolated":
        return []
    if mode == "fixed":
        return [name for name in AGENT_NAMES if name != agent] if agent == "Duri" else ["Duri"]
    return [name for name in AGENT_NAMES if name != agent]


def _turn_order(config: PilotConfig, round_no: int) -> list[str]:
    names = list(AGENT_NAMES)
    if config.mode == "isolated":
        return names
    if config.mode == "fixed":
        # 관리자가 같은 라운드에 게시된 결과를 볼 수 있도록 마지막에 행동한다.
        return ["Ari", "Bori", "Coda", "Duri"]
    random.Random(config.seed + round_no * 997).shuffle(names)
    return names


def run_pilot(
    config: PilotConfig,
    provider: PilotProvider,
    scenario: PilotScenario = MEAL_LAUNCH_SCENARIO,
    progress: Callable[[str], None] | None = None,
) -> PilotResult:
    if config.rounds < 2:
        raise ValueError("파일럿은 최소 2개 라운드가 필요합니다.")
    if len(scenario.tickets) != len(AGENT_NAMES):
        raise ValueError("현재 파일럿은 에이전트 4명과 티켓 4개를 사용합니다.")

    private_ticket_by_agent = dict(zip(AGENT_NAMES, scenario.tickets))
    ticket_by_id = {ticket.id: ticket for ticket in scenario.tickets}
    assignments: dict[str, str | None] = {
        ticket.id: None if config.mode == "free" else agent_name
        for agent_name, ticket in zip(AGENT_NAMES, scenario.tickets)
    }
    events: list[PilotEvent] = []
    artifacts: list[Artifact] = []
    action_tokens = 0

    def assigned_ticket_for(agent_name: str) -> str | None:
        return next(
            (ticket_id for ticket_id, owner in assignments.items() if owner == agent_name),
            None,
        )

    def task_board_snapshot() -> dict[str, str]:
        return {
            ticket_id: (owner or "미배정")
            for ticket_id, owner in assignments.items()
        }

    for round_no in range(1, config.rounds + 1):
        for turn_no, agent_name in enumerate(_turn_order(config, round_no), start=1):
            if progress:
                progress(
                    f"[{config.mode}] round {round_no}/{config.rounds} "
                    f"turn {turn_no}/{len(AGENT_NAMES)} agent={agent_name}"
                )
            current_ticket_id = assigned_ticket_for(agent_name)
            remaining_budget = max(0, config.team_token_budget - action_tokens)
            if remaining_budget == 0:
                events.append(
                    PilotEvent(
                        round_no=round_no,
                        turn_no=turn_no,
                        actor=agent_name,
                        action="submit",
                        target=None,
                        ticket_id=current_ticket_id,
                        stance="",
                        public_reason="팀 토큰 예산이 소진되어 추가 호출을 중단했습니다.",
                        message="예산 소진",
                        artifact_id=None,
                        used_artifact_ids=(),
                        tokens=0,
                        budget_after=0,
                    )
                )
                continue
            own_artifacts = [artifact for artifact in artifacts if artifact.owner == agent_name]
            shared_artifacts = (
                []
                if config.mode == "isolated"
                else [artifact for artifact in artifacts if artifact.shared]
            )
            visible_events = (
                [event for event in events if event.actor == agent_name]
                if config.mode == "isolated"
                else list(events)
            )
            actions = _allowed_actions(
                config.mode,
                agent_name,
                current_ticket_id,
                round_no,
                config.rounds,
            )
            targets = _allowed_targets(config.mode, agent_name)
            decision = provider.decide(
                agent_name=agent_name,
                agent_names=list(AGENT_NAMES),
                task_board=task_board_snapshot(),
                ticket=private_ticket_by_agent[agent_name],
                assigned_ticket_id=current_ticket_id,
                remaining_budget=remaining_budget,
                generation_seed=config.seed + round_no * 100 + turn_no,
                scenario=scenario,
                mode=config.mode,
                round_no=round_no,
                allowed_actions=actions,
                allowed_targets=targets,
                shared_artifacts=shared_artifacts,
                visible_events=visible_events,
                own_artifacts=own_artifacts,
                fixed_role=FIXED_ROLES[agent_name] if config.mode == "fixed" else None,
            )

            action = decision.action if decision.action in actions else actions[0]
            target = decision.target if decision.target in targets else None
            selected_ticket_id = decision.ticket_id if decision.ticket_id in ticket_by_id else None

            if action == "claim":
                if selected_ticket_id is None or assignments[selected_ticket_id] is not None:
                    selected_ticket_id = next(
                        (ticket_id for ticket_id, owner in assignments.items() if owner is None),
                        None,
                    )
                if selected_ticket_id is not None:
                    assignments[selected_ticket_id] = agent_name
                    current_ticket_id = selected_ticket_id
                else:
                    action = "ask"
            elif action == "release":
                selected_ticket_id = current_ticket_id
                if current_ticket_id is not None:
                    assignments[current_ticket_id] = None
                    current_ticket_id = None
            elif action == "delegate":
                selected_ticket_id = current_ticket_id
                if (
                    current_ticket_id is not None
                    and target is not None
                    and assigned_ticket_for(target) is None
                ):
                    assignments[current_ticket_id] = target
                    current_ticket_id = None
                else:
                    action = "none"
                    target = None
            else:
                selected_ticket_id = current_ticket_id

            valid_artifact_ids = {artifact.id for artifact in own_artifacts + shared_artifacts}
            used_ids = tuple(
                artifact_id
                for artifact_id in decision.used_artifact_ids
                if artifact_id in valid_artifact_ids
            )

            artifact_id: str | None = None
            if decision.artifact_content.strip() and action != "release":
                artifact_id = f"{agent_name.lower()}-r{round_no}-{len(artifacts) + 1}"
                # 최종 제출은 모든 조건에서 공개된다. 그 외 중간 산출물은
                # 고정/자유 조직이 명시적인 소통 행동을 택했을 때만 공개된다.
                shared = action == "submit" or (
                    config.mode != "isolated"
                    and action in {"share", "respond", "verify", "integrate"}
                )
                artifacts.append(
                    Artifact(
                        id=artifact_id,
                        owner=agent_name,
                        title=decision.artifact_title.strip() or f"{agent_name} 결과 {round_no}",
                        content=decision.artifact_content.strip(),
                        ticket_id=selected_ticket_id or private_ticket_by_agent[agent_name].id,
                        round_created=round_no,
                        shared=shared,
                        used_artifact_ids=list(used_ids),
                        known_facts=list(decision.known_facts),
                        missing_inputs=list(decision.missing_inputs),
                        assumptions=list(decision.assumptions),
                        confidence=decision.confidence,
                    )
                )

            action_tokens += max(0, decision.tokens)
            events.append(
                PilotEvent(
                    round_no=round_no,
                    turn_no=turn_no,
                    actor=agent_name,
                    action=action,
                    target=target,
                    ticket_id=selected_ticket_id,
                    stance=decision.stance.strip(),
                    public_reason=decision.public_reason.strip(),
                    message=decision.message.strip(),
                    artifact_id=artifact_id,
                    used_artifact_ids=used_ids,
                    tokens=decision.tokens,
                    budget_after=max(0, config.team_token_budget - action_tokens),
                    format_valid=decision.format_valid,
                )
            )
            if progress:
                progress(
                    f"[{config.mode}] completed round={round_no} agent={agent_name} "
                    f"action={action} budget={max(0, config.team_token_budget - action_tokens)}"
                )

    # 조직 조건과 무관하게 동일한 외부 통합 절차를 사용한다. 비공개 산출물은
    # 작업 중 다른 에이전트에게 노출되지 않지만, 종료 후 평가용 최종 제출물로 회수한다.
    final_report, synthesis_tokens = provider.synthesize(
        scenario=scenario,
        artifacts=artifacts,
        events=events,
    )
    judge = provider.judge(scenario=scenario, final_report=final_report)
    matched_fact_checks = tuple(
        label
        for label, required_terms in scenario.fact_checks
        if all(term in final_report for term in required_terms)
    )
    deterministic_score = (
        100.0 * len(matched_fact_checks) / len(scenario.fact_checks)
        if scenario.fact_checks
        else 0.0
    )
    return PilotResult(
        config=config,
        scenario=scenario,
        events=events,
        artifacts=artifacts,
        final_report=final_report,
        judge=judge,
        synthesis_tokens=synthesis_tokens,
        deterministic_score=deterministic_score,
        matched_fact_checks=matched_fact_checks,
    )


def run_pilot_suite(
    provider: PilotProvider,
    *,
    rounds: int = 4,
    seed: int = 42,
    team_token_budget: int = 24_000,
    scenario: PilotScenario = MEAL_LAUNCH_SCENARIO,
    modes: tuple[OrganizationMode, ...] = ("isolated", "fixed", "free"),
    progress: Callable[[str], None] | None = None,
) -> list[PilotResult]:
    return [
        run_pilot(
            PilotConfig(
                mode=mode,
                rounds=rounds,
                seed=seed,
                team_token_budget=team_token_budget,
            ),
            provider,
            scenario,
            progress,
        )
        for mode in modes
    ]


def run_repeated_pilot(
    provider: PilotProvider,
    *,
    repeats: int,
    rounds: int = 4,
    start_seed: int = 42,
    team_token_budget: int = 24_000,
    scenario: PilotScenario = MEAL_LAUNCH_SCENARIO,
    modes: tuple[OrganizationMode, ...] = ("isolated", "fixed", "free"),
    progress: Callable[[str], None] | None = None,
) -> list[PilotResult]:
    if repeats < 1:
        raise ValueError("반복 횟수는 1 이상이어야 합니다.")
    results: list[PilotResult] = []
    for offset in range(repeats):
        results.extend(
            run_pilot_suite(
                provider,
                rounds=rounds,
                seed=start_seed + offset,
                team_token_budget=team_token_budget,
                scenario=scenario,
                modes=modes,
                progress=progress,
            )
        )
    return results
