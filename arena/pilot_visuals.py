from __future__ import annotations

from collections import Counter

import pandas as pd

from .pilot_models import PilotResult


MODE_LABELS = {
    "isolated": "단독 수행",
    "fixed": "고정 조직",
    "free": "자유 조직",
}


def comparison_frame(results: list[PilotResult]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "조직 조건": MODE_LABELS[result.config.mode],
                "품질": round(result.judge.quality, 1),
                "코드 채점": round(result.deterministic_score, 1),
                "전체 토큰": result.total_tokens,
                "소통 행동": result.communication_events,
                "소통 토큰": result.communication_tokens,
                "1천 토큰당 품질": round(result.quality_per_1k_tokens, 2),
                "도움 요청": result.help_requests,
                "응답": result.responses,
                "공유 산출물": result.shared_artifacts,
                "고유 타인 산출물 재사용": result.unique_cross_agent_artifacts_reused,
                "전체 재사용 참조": result.cross_agent_reuse,
                "관계 수": result.relation_count,
                "작업 선택": result.claims,
                "작업 위임": result.delegations,
                "입장 변화": result.stance_changes,
                "중복 작업률": round(result.duplicate_work_rate, 3),
                "예산 초과": result.budget_exceeded,
                "형식 실패": result.format_failures,
            }
            for result in results
        ]
    )


def aggregate_comparison_frame(results: list[PilotResult]) -> pd.DataFrame:
    frame = comparison_frame(results)
    grouped = (
        frame.groupby("조직 조건", sort=False)
        .agg(
            실행수=("품질", "size"),
            평균_품질=("품질", "mean"),
            평균_코드채점=("코드 채점", "mean"),
            품질_표준편차=("품질", "std"),
            평균_토큰=("전체 토큰", "mean"),
            평균_소통행동=("소통 행동", "mean"),
            평균_소통토큰=("소통 토큰", "mean"),
            평균_토큰효율=("1천 토큰당 품질", "mean"),
            평균_도움요청=("도움 요청", "mean"),
            평균_고유재사용=("고유 타인 산출물 재사용", "mean"),
            평균_전체참조=("전체 재사용 참조", "mean"),
            평균_관계수=("관계 수", "mean"),
            평균_작업선택=("작업 선택", "mean"),
            평균_작업위임=("작업 위임", "mean"),
            평균_입장변화=("입장 변화", "mean"),
            평균_중복작업률=("중복 작업률", "mean"),
            평균_형식실패=("형식 실패", "mean"),
        )
        .reset_index()
    )
    grouped["품질_표준편차"] = grouped["품질_표준편차"].fillna(0.0)
    for column in grouped.columns:
        if column not in {"조직 조건", "실행수"}:
            grouped[column] = grouped[column].round(1)
    return grouped


def pilot_event_frame(result: PilotResult) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "라운드": event.round_no,
                "순서": event.turn_no,
                "에이전트": event.actor,
                "행동": event.action,
                "작업": event.ticket_id or "-",
                "현재 입장": event.stance or "-",
                "대상": event.target or "-",
                "공개 이유": event.public_reason,
                "메시지": event.message,
                "생성 산출물": event.artifact_id or "-",
                "사용한 산출물": ", ".join(event.used_artifact_ids) or "-",
                "토큰": event.tokens,
                "남은 예산": event.budget_after,
                "형식": "정상" if event.format_valid else "복구됨",
            }
            for event in result.events
        ]
    )


def artifact_frame(result: PilotResult) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "ID": artifact.id,
                "작성자": artifact.owner,
                "제목": artifact.title,
                "공유": "공개" if artifact.shared else "비공개",
                "사용한 산출물": ", ".join(artifact.used_artifact_ids) or "-",
                "내용": artifact.content,
            }
            for artifact in result.artifacts
        ]
    )


def emergence_moments(result: PilotResult) -> list[dict[str, str | int]]:
    """발표에서 설명할 수 있는 협업의 첫 전환점들을 시간순으로 반환한다."""
    moments: list[dict[str, str | int]] = []
    artifact_owner = {artifact.id: artifact.owner for artifact in result.artifacts}

    first_request = next((event for event in result.events if event.action == "ask"), None)

    first_claim = next((event for event in result.events if event.action == "claim"), None)
    if first_claim:
        ticket_titles = {ticket.id: ticket.title for ticket in result.scenario.tickets}
        claimed_title = ticket_titles.get(first_claim.ticket_id or "", first_claim.ticket_id or "작업")
        moments.append(
            {
                "round": first_claim.round_no,
                "actor": first_claim.actor,
                "label": "자율 작업 선택",
                "detail": f"'{claimed_title}' 업무를 스스로 선택",
            }
        )
    if first_request:
        moments.append(
            {
                "round": first_request.round_no,
                "actor": first_request.actor,
                "label": "도움 요청",
                "detail": first_request.message or first_request.public_reason,
            }
        )

    first_response = next((event for event in result.events if event.action == "respond"), None)
    if first_response:
        moments.append(
            {
                "round": first_response.round_no,
                "actor": first_response.actor,
                "label": "동료의 응답",
                "detail": first_response.message or first_response.public_reason,
            }
        )

    first_reuse = next(
        (
            event
            for event in result.events
            if any(
                artifact_owner.get(artifact_id) not in (None, event.actor)
                for artifact_id in event.used_artifact_ids
            )
        ),
        None,
    )
    if first_reuse:
        owners = sorted(
            {
                artifact_owner[artifact_id]
                for artifact_id in first_reuse.used_artifact_ids
                if artifact_owner.get(artifact_id) not in (None, first_reuse.actor)
            }
        )
        moments.append(
            {
                "round": first_reuse.round_no,
                "actor": first_reuse.actor,
                "label": "타인 결과 재사용",
                "detail": f"{', '.join(owners)}의 산출물을 실제 결과에 반영",
            }
        )

    latest_stance: dict[str, str] = {}
    first_stance_change = None
    for event in result.events:
        if not event.stance:
            continue
        previous = latest_stance.get(event.actor)
        if previous and previous != event.stance:
            first_stance_change = (event, previous)
            break
        latest_stance[event.actor] = event.stance
    if first_stance_change:
        event, previous = first_stance_change
        moments.append(
            {
                "round": event.round_no,
                "actor": event.actor,
                "label": "근거에 따른 입장 변화",
                "detail": f"{previous} → {event.stance}",
            }
        )

    return sorted(moments, key=lambda item: int(item["round"]))


def pilot_relation_dot(result: PilotResult) -> str:
    edges = Counter(
        (event.actor, event.target, event.action)
        for event in result.events
        if event.target is not None
    )
    reuse_edges = Counter()
    artifact_owner = {artifact.id: artifact.owner for artifact in result.artifacts}
    for event in result.events:
        for artifact_id in event.used_artifact_ids:
            owner = artifact_owner.get(artifact_id)
            if owner and owner != event.actor:
                reuse_edges[(owner, event.actor)] += 1

    lines = [
        "digraph pilot {",
        '  graph [bgcolor="transparent", rankdir=LR, pad=0.2];',
        '  node [shape=circle, style="filled", fillcolor="#EEF1FF", color="#6A65C8", fontname="Arial"];',
        '  edge [color="#8B91A8", fontname="Arial", fontsize=10];',
    ]
    for name in ("Ari", "Bori", "Coda", "Duri"):
        lines.append(f'  {name} [label="{name}"];')
    for (source, target, action), count in edges.items():
        lines.append(
            f'  {source} -> {target} [label="{action} {count}", penwidth={1 + count * 0.35:.2f}];'
        )
    for (source, target), count in reuse_edges.items():
        lines.append(
            f'  {source} -> {target} [label="재사용 {count}", color="#19A581", penwidth={2 + count * 0.55:.2f}];'
        )
    lines.append("}")
    return "\n".join(lines)
