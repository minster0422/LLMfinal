#!/usr/bin/env python3
"""Recalculate final tables and figures directly from preserved result JSON."""

from __future__ import annotations

import csv
import json
import statistics
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parents[1]
# The clean GitHub submission keeps only the raw JSON files needed for the
# reported tables.  Point at that public, portable path instead of the private
# server-export directory used during development.
RESULT_ROOT = ROOT / "evidence" / "results"
OUTPUT = ROOT / "analysis" / "final_results"

ORGANIZATION_FILES = [
    "granular_comparison_quick_20261129.json",
    "granular_comparison_more_20261129.json",
]
VISIBILITY_FILES = [
    "shared_visibility_ablation_20261129.json",
    "shared_visibility_ablation_more_20261129.json",
]


def load_summaries(names: list[str]) -> list[dict]:
    rows = []
    for name in names:
        payload = json.loads((RESULT_ROOT / name).read_text(encoding="utf-8"))
        rows.extend(payload["summary"])
    for row in rows:
        row["tokens"] = row["input_tokens"] + row["output_tokens"]
    return rows


def aggregate(rows: list[dict], order: list[str]) -> list[dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        groups[row["condition"]].append(row)

    output = []
    for condition in order:
        items = groups[condition]
        record: dict[str, object] = {
            "condition": condition,
            "n": len(items),
            "valid_n": sum(bool(item["valid"]) for item in items),
        }
        for source, label in (
            ("calls", "actions"),
            ("tokens", "tokens"),
            ("elapsed_seconds", "seconds"),
        ):
            values = [float(item[source]) for item in items]
            record[f"{label}_mean"] = statistics.fmean(values)
            record[f"{label}_sd"] = statistics.stdev(values) if len(values) > 1 else 0.0
        output.append(record)
    return output


def write_csv(path: Path, rows: list[dict]) -> None:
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


def rounded_integer(value: float) -> int:
    return int(Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def plot_metrics(rows: list[dict], labels: list[str], title: str, output: Path) -> None:
    metrics = [
        ("actions", "Actions"),
        ("tokens", "Total tokens"),
        ("seconds", "Time (s)"),
    ]
    colors = ["#64748b", "#4f6f9f", "#173f7a"][: len(rows)]
    fig, axes = plt.subplots(1, 3, figsize=(10.8, 3.6))
    for axis, (key, ylabel) in zip(axes, metrics):
        means = [row[f"{key}_mean"] for row in rows]
        errors = [row[f"{key}_sd"] for row in rows]
        axis.bar(labels, means, yerr=errors, color=colors, capsize=4, width=0.62)
        axis.set_ylabel(ylabel)
        axis.grid(axis="y", color="#d9e0e8", linewidth=0.7)
        axis.set_axisbelow(True)
        axis.spines[["top", "right"]].set_visible(False)
        axis.tick_params(axis="x", labelrotation=18)
        for index, value in enumerate(means):
            display = f"{rounded_integer(value):,}" if key == "tokens" else f"{value:.1f}"
            axis.text(index, value + max(means) * 0.035, display, ha="center", va="bottom", fontsize=9)
    fig.suptitle(title, fontsize=14, fontweight="bold")
    fig.tight_layout()
    fig.savefig(output, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def write_markdown(org: list[dict], visibility: list[dict]) -> None:
    lines = [
        "# 최종 실험 자동 집계",
        "",
        "이 문서는 보존된 원본 JSON에서 자동 생성했다. 평균 뒤 괄호는 표준편차다.",
        "",
        "## 조직 조건 비교",
        "",
        "| 조건 | n | 유효 | 행동 | 토큰 | 시간(초) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in org:
        lines.append(
            f"| {row['condition']} | {row['n']} | {row['valid_n']}/{row['n']} | "
            f"{row['actions_mean']:.2f} ({row['actions_sd']:.2f}) | "
            f"{rounded_integer(row['tokens_mean']):,} ({rounded_integer(row['tokens_sd']):,}) | "
            f"{row['seconds_mean']:.2f} ({row['seconds_sd']:.2f}) |"
        )
    lines.extend(
        [
            "",
            "![조직 조건 비교](organization_comparison.png)",
            "",
            "## 공유 상태 가시성",
            "",
            "| 조건 | n | 유효 | 행동 | 토큰 | 시간(초) |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for row in visibility:
        lines.append(
            f"| {row['condition']} | {row['n']} | {row['valid_n']}/{row['n']} | "
            f"{row['actions_mean']:.2f} ({row['actions_sd']:.2f}) | "
            f"{rounded_integer(row['tokens_mean']):,} ({rounded_integer(row['tokens_sd']):,}) | "
            f"{row['seconds_mean']:.2f} ({row['seconds_sd']:.2f}) |"
        )
    live = next(row for row in visibility if row["condition"] == "free_live")
    delayed = next(row for row in visibility if row["condition"] == "free_round_delayed")
    lines.extend(
        [
            "",
            "![공유 상태 가시성 비교](shared_visibility_ablation.png)",
            "",
            "## 지연 조건의 증가율",
            "",
            f"- 행동: {(delayed['actions_mean'] / live['actions_mean'] - 1) * 100:.1f}%",
            f"- 토큰: {(delayed['tokens_mean'] / live['tokens_mean'] - 1) * 100:.1f}%",
            f"- 시간: {(delayed['seconds_mean'] / live['seconds_mean'] - 1) * 100:.1f}%",
            "",
        ]
    )
    (OUTPUT / "FINAL_RESULTS.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    organization = aggregate(
        load_summaries(ORGANIZATION_FILES),
        ["solo", "fixed_roles", "free_organization"],
    )
    visibility = aggregate(
        load_summaries(VISIBILITY_FILES),
        ["free_live", "free_round_delayed"],
    )
    write_csv(OUTPUT / "organization_summary.csv", organization)
    write_csv(OUTPUT / "shared_visibility_summary.csv", visibility)
    plot_metrics(
        organization,
        ["Solo", "Fixed roles", "Free organization"],
        "Organization conditions (mean ± SD, n=4)",
        OUTPUT / "organization_comparison.png",
    )
    plot_metrics(
        visibility,
        ["Live state", "Round-delayed"],
        "Shared-state visibility (mean ± SD, n=4)",
        OUTPUT / "shared_visibility_ablation.png",
    )
    write_markdown(organization, visibility)
    print(f"saved: {OUTPUT}")
    print(f"organization runs: {sum(row['n'] for row in organization)}")
    print(f"visibility runs: {sum(row['n'] for row in visibility)}")


if __name__ == "__main__":
    main()
