"""CLI for deterministic Game Jam validation."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from game_jam.validator import validate_game


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("game", type=Path)
    args = parser.parse_args()
    with args.game.open("r", encoding="utf-8") as file:
        report = validate_game(json.load(file))
    if report.valid:
        print(f"PASS nodes={len(report.reachable_nodes)} endings={len(report.reachable_endings)}")
        return 0
    for issue in report.issues:
        print(f"FAIL {issue.code} {issue.path}: {issue.message}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
