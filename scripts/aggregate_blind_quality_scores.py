#!/usr/bin/env python3
"""Aggregate blinded game-quality CSV files and unblind by condition.

Usage:
    python agent_arena/scripts/aggregate_blind_quality_scores.py \
        evaluator_a.csv evaluator_b.csv

Outputs are written to ``agent_arena/evaluation/aggregated`` unless ``--output``
is supplied. Each unique game is counted once; repeated byte-identical runs are
not treated as independent quality samples.
"""

from __future__ import annotations

import argparse
import csv
import itertools
import math
import statistics
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MAPPING = ROOT / "evaluation" / "blind_id_mapping.csv"
CRITERIA = ("coherence", "choice", "connection", "interest")


def read_mapping(path: Path) -> dict[str, dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    mapping = {row["blind_id"].strip(): row for row in rows}
    if not mapping:
        raise ValueError(f"mapping is empty: {path}")
    return mapping


def parse_score(raw: str, *, file: Path, blind_id: str, criterion: str) -> float:
    try:
        value = float(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{file.name} {blind_id} {criterion}: missing or non-numeric score") from exc
    if not 1 <= value <= 5:
        raise ValueError(f"{file.name} {blind_id} {criterion}: score {value} is outside 1..5")
    return value


def read_scores(paths: list[Path], mapping: dict[str, dict[str, str]]) -> list[dict]:
    records: list[dict] = []
    evaluator_names: set[str] = set()
    for path in paths:
        evaluator = path.stem
        if evaluator in evaluator_names:
            raise ValueError(f"duplicate evaluator name from filename stem: {evaluator}")
        evaluator_names.add(evaluator)
        with path.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        seen: set[str] = set()
        for row in rows:
            blind_id = (row.get("blind_id") or "").strip()
            if not blind_id:
                continue
            if blind_id not in mapping:
                raise ValueError(f"{path.name}: unknown blind_id {blind_id}")
            if blind_id in seen:
                raise ValueError(f"{path.name}: duplicate blind_id {blind_id}")
            seen.add(blind_id)
            record = {
                "evaluator": evaluator,
                "blind_id": blind_id,
                "condition": mapping[blind_id]["condition"],
                "title": mapping[blind_id]["title"],
                "comment": (row.get("comment") or "").strip(),
            }
            for criterion in CRITERIA:
                record[criterion] = parse_score(
                    row.get(criterion, ""), file=path, blind_id=blind_id, criterion=criterion
                )
            record["mean"] = statistics.fmean(record[key] for key in CRITERIA)
            records.append(record)
        missing = sorted(set(mapping) - seen)
        if missing:
            raise ValueError(f"{path.name}: missing ratings for {', '.join(missing)}")
    return records


def mean_sd(values: list[float]) -> tuple[float, float]:
    if not values:
        return math.nan, math.nan
    return statistics.fmean(values), statistics.stdev(values) if len(values) > 1 else 0.0


def aggregate_by_game(records: list[dict]) -> list[dict]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        grouped[record["blind_id"]].append(record)
    output = []
    for blind_id, rows in sorted(grouped.items()):
        item = {
            "blind_id": blind_id,
            "condition": rows[0]["condition"],
            "title": rows[0]["title"],
            "n_evaluators": len(rows),
        }
        for criterion in CRITERIA:
            item[criterion] = statistics.fmean(row[criterion] for row in rows)
        item["mean"] = statistics.fmean(item[key] for key in CRITERIA)
        output.append(item)
    return output


def aggregate_by_condition(games: list[dict]) -> list[dict]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for game in games:
        grouped[game["condition"]].append(game)
    output = []
    for condition in ("solo", "fixed_roles", "free_organization"):
        rows = grouped.get(condition, [])
        if not rows:
            continue
        item = {"condition": condition, "n_unique_games": len(rows)}
        for criterion in (*CRITERIA, "mean"):
            mean, sd = mean_sd([row[criterion] for row in rows])
            item[f"{criterion}_mean"] = mean
            item[f"{criterion}_sd"] = sd
        output.append(item)
    return output


def evaluator_pair_mae(records: list[dict]) -> list[dict]:
    by_evaluator: dict[str, dict[str, dict]] = defaultdict(dict)
    for record in records:
        by_evaluator[record["evaluator"]][record["blind_id"]] = record
    output = []
    for left, right in itertools.combinations(sorted(by_evaluator), 2):
        common = sorted(set(by_evaluator[left]) & set(by_evaluator[right]))
        differences = [
            abs(by_evaluator[left][blind_id][criterion] - by_evaluator[right][blind_id][criterion])
            for blind_id in common
            for criterion in CRITERIA
        ]
        output.append(
            {
                "evaluator_a": left,
                "evaluator_b": right,
                "n_common_games": len(common),
                "mean_absolute_score_difference": statistics.fmean(differences),
            }
        )
    return output


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    key: f"{value:.3f}" if isinstance(value, float) else value
                    for key, value in row.items()
                }
            )


def write_report(path: Path, condition_rows: list[dict], agreement_rows: list[dict], evaluators: int) -> None:
    lines = [
        "# 블라인드 게임 품질 평가 결과",
        "",
        f"- 평가자 수: {evaluators}",
        "- 집계 단위: SHA-256으로 중복 제거한 고유 게임",
        "- 점수 범위: 1점에서 5점",
        "",
        "## 조건별 고유 게임 평균",
        "",
        "| 조건 | 고유 게임 | 일관성 | 선택 의미 | 연결 | 흥미 | 전체 평균 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in condition_rows:
        lines.append(
            "| {condition} | {n_unique_games} | {coherence_mean:.2f} | {choice_mean:.2f} | "
            "{connection_mean:.2f} | {interest_mean:.2f} | {mean_mean:.2f} |".format(**row)
        )
    lines.extend(["", "표준편차와 게임별 점수는 함께 생성된 CSV를 참조한다.", ""])
    if agreement_rows:
        lines.extend(["## 평가자 간 차이", ""])
        for row in agreement_rows:
            lines.append(
                f"- {row['evaluator_a']} 대 {row['evaluator_b']}: "
                f"평균 절대 점수 차이 {row['mean_absolute_score_difference']:.2f}점"
            )
        lines.append("")
    lines.extend(
        [
            "## 해석 시 주의",
            "",
            "- 이 평가는 작은 선택형 게임의 내용 품질을 보조적으로 비교한다.",
            "- 조건별 고유 게임 수가 다르므로 우열을 일반화하지 않는다.",
            "- 구조 유효성은 deterministic validator 결과와 별도로 보고한다.",
            "- 반복 실행에서 완전히 동일한 게임은 독립 표본으로 중복 계산하지 않았다.",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("score_csv", nargs="+", type=Path)
    parser.add_argument("--mapping", type=Path, default=DEFAULT_MAPPING)
    parser.add_argument("--output", type=Path, default=ROOT / "evaluation" / "aggregated")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    mapping = read_mapping(args.mapping)
    records = read_scores(args.score_csv, mapping)
    games = aggregate_by_game(records)
    conditions = aggregate_by_condition(games)
    agreement = evaluator_pair_mae(records)
    args.output.mkdir(parents=True, exist_ok=True)
    write_csv(args.output / "quality_scores_detail.csv", records)
    write_csv(args.output / "quality_scores_by_game.csv", games)
    write_csv(args.output / "quality_scores_by_condition.csv", conditions)
    write_csv(args.output / "evaluator_agreement.csv", agreement)
    write_report(args.output / "QUALITY_EVALUATION_REPORT.md", conditions, agreement, len({r['evaluator'] for r in records}))
    print(f"evaluators: {len({r['evaluator'] for r in records})}")
    print(f"unique games: {len(games)}")
    print(f"saved: {args.output}")


if __name__ == "__main__":
    main()
