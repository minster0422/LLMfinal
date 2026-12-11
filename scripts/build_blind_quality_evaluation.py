#!/usr/bin/env python3
"""Build a local, condition-blinded quality evaluation packet.

The evaluator HTML contains only blind IDs and game content. The condition/seed
mapping is written to a separate CSV so it can be withheld until scoring ends.
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RESULT_ROOT = (
    ROOT
    / "evidence"
    / "extracted"
    / "server_export_20261203_161926"
    / "results_tree"
)
INPUTS = [
    RESULT_ROOT / "granular_comparison_quick_20261129.json",
    RESULT_ROOT / "granular_comparison_more_20261129.json",
]
OUTPUT_DIR = ROOT / "evaluation"
SHUFFLE_SEED = 20261204


def canonical_game(game: dict) -> str:
    return json.dumps(game, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def collect_unique_games() -> list[dict]:
    grouped: dict[str, dict] = {}
    occurrences: dict[str, list[dict]] = defaultdict(list)

    for path in INPUTS:
        payload = json.loads(path.read_text(encoding="utf-8"))
        for item in payload["runs"]:
            game = item["official_game"]
            canonical = canonical_game(game)
            digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
            grouped.setdefault(digest, game)
            occurrences[digest].append(
                {
                    "condition": item["run"]["condition"],
                    "seed": item["run"]["seed"],
                    "source": path.name,
                }
            )

    records = [
        {"hash": digest, "game": game, "occurrences": occurrences[digest]}
        for digest, game in grouped.items()
    ]
    random.Random(SHUFFLE_SEED).shuffle(records)
    for index, record in enumerate(records, start=1):
        record["blind_id"] = f"G{index:02d}"
    return records


def write_mapping(records: list[dict]) -> None:
    path = OUTPUT_DIR / "blind_id_mapping.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["blind_id", "sha256", "condition", "seeds", "title", "source_files"],
        )
        writer.writeheader()
        for record in records:
            occurrences = record["occurrences"]
            conditions = sorted({item["condition"] for item in occurrences})
            writer.writerow(
                {
                    "blind_id": record["blind_id"],
                    "sha256": record["hash"],
                    "condition": ",".join(conditions),
                    "seeds": ",".join(str(item["seed"]) for item in occurrences),
                    "title": record["game"]["metadata"]["title"],
                    "source_files": ",".join(sorted({item["source"] for item in occurrences})),
                }
            )


def write_evaluator_html(records: list[dict]) -> None:
    evaluator_games = [
        {"blind_id": record["blind_id"], "game": record["game"]}
        for record in records
    ]
    embedded = json.dumps(evaluator_games, ensure_ascii=False).replace("</", "<\\/")
    template = (ROOT / "evaluation" / "blind_quality_evaluation.template.html").read_text(
        encoding="utf-8"
    )
    html = template.replace("__BLIND_GAMES_JSON__", embedded)
    (OUTPUT_DIR / "blind_quality_evaluation.html").write_text(html, encoding="utf-8")


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    records = collect_unique_games()
    write_mapping(records)
    write_evaluator_html(records)
    total_runs = sum(len(record["occurrences"]) for record in records)
    print(f"built: {len(records)} unique games from {total_runs} runs")
    print(OUTPUT_DIR / "blind_quality_evaluation.html")
    print(OUTPUT_DIR / "blind_id_mapping.csv")


if __name__ == "__main__":
    main()
