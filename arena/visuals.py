from __future__ import annotations

from collections import Counter

import pandas as pd

from .engine import ArenaResult


def event_frame(result: ArenaResult) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "라운드": event.round_no,
                "순서": event.turn_no,
                "에이전트": event.actor,
                "행동": event.action,
                "대상": event.target or "-",
                "내용": event.detail,
                "토큰": event.tokens,
                "점수 변화": round(event.score_delta, 2),
            }
            for event in result.events
        ]
    )


def score_frame(result: ArenaResult) -> pd.DataFrame:
    rows: list[dict[str, float | int | str]] = []
    for agent in result.agents:
        for round_no, score in enumerate(agent.score_history, start=1):
            rows.append({"라운드": round_no, "에이전트": agent.name, "누적 점수": round(score, 2)})
    return pd.DataFrame(rows)


def relation_dot(result: ArenaResult) -> str:
    edges = Counter(
        (event.actor, event.target)
        for event in result.events
        if event.target is not None
    )
    lines = [
        "digraph arena {",
        '  graph [bgcolor="transparent", rankdir=LR, pad=0.2];',
        '  node [shape=circle, style="filled", fillcolor="#E8F0FF", color="#5577CC", fontname="Arial"];',
        '  edge [color="#7B8DB5", fontname="Arial"];',
    ]
    for agent in result.agents:
        lines.append(f'  {agent.name} [label="{agent.name}\\n{agent.score:.0f}점"];')
    for (source, target), weight in edges.items():
        lines.append(f'  {source} -> {target} [label="{weight}", penwidth={1 + weight * 0.45:.2f}];')
    lines.append("}")
    return "\n".join(lines)

