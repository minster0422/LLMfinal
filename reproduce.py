#!/usr/bin/env python3
"""GPU-free verification of the submitted code, data, and reported results."""

from __future__ import annotations

import csv
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
REQUIRED_DATA = [
    "granular_comparison_quick_20261129.json",
    "granular_comparison_more_20261129.json",
    "shared_visibility_ablation_20261129.json",
    "shared_visibility_ablation_more_20261129.json",
]


def run(*args: str) -> None:
    print(f"\n$ {' '.join(args)}", flush=True)
    subprocess.run(args, cwd=ROOT, check=True)


def require_files() -> None:
    missing = [
        str(ROOT / "evidence" / "results" / name)
        for name in REQUIRED_DATA
        if not (ROOT / "evidence" / "results" / name).is_file()
    ]
    if missing:
        raise FileNotFoundError("missing required experiment data:\n" + "\n".join(missing))


def check_summary() -> None:
    expected_rows = {
        "organization_summary.csv": 3,
        "shared_visibility_summary.csv": 2,
    }
    for name, expected in expected_rows.items():
        path = ROOT / "analysis" / "final_results" / name
        with path.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        if len(rows) != expected:
            raise ValueError(f"{name}: expected {expected} rows, got {len(rows)}")
        if any(int(row["n"]) != 4 or int(row["valid_n"]) != 4 for row in rows):
            raise ValueError(f"{name}: expected four valid runs per condition")


def main() -> int:
    print("Agent Arena submission reproduction")
    print(f"Python: {sys.version.split()[0]}")
    print(f"Root: {ROOT}")
    require_files()
    run(sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v")
    run(sys.executable, "-m", "game_jam.validate_game", "results/generated_team_escape.json")
    run(sys.executable, "scripts/summarize_final_experiments.py")
    check_summary()
    print("\nREPRODUCTION_PASS")
    print("- tests passed")
    print("- representative game is structurally valid")
    print("- tables and figures were regenerated from evidence/results/*.json")
    print("- full LLM inference requires a CUDA GPU and requirements_server.txt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
