#!/usr/bin/env python3
"""Create a clean, non-destructive final submission package."""

from __future__ import annotations

import argparse
import hashlib
import shutil
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
DEFAULT_TARGET = DIST / "AgentArena_20221275_이민성_제출본"

FILES = [
    ".gitignore",
    ".env.example",
    ".github/workflows/tests.yml",
    "README.md",
    "reproduce.py",
    "requirements.txt",
    "requirements_server.txt",
    "run_game_jam_granular_pilot.py",
    "run_game_jam_comparison.py",
    "run_shared_visibility_ablation.py",
    "results/generated_team_escape.json",
    "analysis/final_results/FINAL_RESULTS.md",
    "analysis/final_results/organization_summary.csv",
    "analysis/final_results/shared_visibility_summary.csv",
    "analysis/final_results/organization_comparison.png",
    "analysis/final_results/shared_visibility_ablation.png",
    "demo/Agent_Arena_Integrated_Demo.html",
    "demo/Agent_Arena_Integrated_Demo_preview.png",
    "demo/Agent_Arena_Integrated_Demo_trace.png",
    "demo/Agent_Arena_Integrated_Demo_structure.png",
    "demo/README.md",
    "evaluation/README.md",
    "evaluation/blind_quality_evaluation.html",
    "evaluation/blind_quality_evaluation.template.html",
    "evaluation/blind_id_mapping.csv",
    "docs/RELATED_WORKS_POSITIONING.md",
    "docs/FINAL_REPORT_DRAFT.md",
    "docs/FINAL_SUBMISSION_SCOPE.md",
    "docs/VALIDATION_REPORT_20261205.md",
    "docs/REPRODUCIBILITY.md",
    "evidence/README.md",
    "report/AgentArena_최종보고서_20221275_이민성.docx",
    "report/AgentArena_최종보고서_20221275_이민성.pdf",
    "presentation/LLM_Project_20221275_이민성.pptx",
    "presentation/LLM_Project_20221275_이민성.pdf",
]

DIRECTORIES = [
    "arena",
    "game_jam",
    "scripts",
]

TEST_FILES = [
    "test_action_guard.py",
    "test_collaboration_gate.py",
    "test_comparison_runner.py",
    "test_game_jam_validator.py",
    "test_granular_pilot.py",
    "test_granular_tools.py",
    "test_llm_diagnostic.py",
    "test_quality_aggregation.py",
    "test_qwen_tool_adapter.py",
    "test_tool_protocol.py",
]

EVIDENCE_FILES = [
    "granular_free_pilot_20261129.json",
    "granular_free_pilot_20261129.jsonl",
    "granular_comparison_quick_20261129.json",
    "granular_comparison_more_20261129.json",
    "shared_visibility_ablation_20261129.json",
    "shared_visibility_ablation_more_20261129.json",
    "final_order_check_20261201.json",
]

SERVER_EXPORT = (
    ROOT
    / "evidence"
    / "extracted"
    / "server_export_20261203_161926"
)


def ignore_generated(_directory: str, names: list[str]) -> set[str]:
    ignored = {name for name in names if name == "__pycache__" or name.endswith((".pyc", ".pyo"))}
    ignored.update({"aggregated"} & set(names))
    return ignored


def copy_relative(source_root: Path, target_root: Path, relative: str) -> None:
    source = source_root / relative
    target = target_root / relative
    if not source.exists():
        raise FileNotFoundError(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def build_manifest(target: Path) -> None:
    rows = []
    for path in sorted(item for item in target.rglob("*") if item.is_file()):
        relative = path.relative_to(target)
        if (
            path.name == "MANIFEST_SHA256.txt"
            or ".git" in relative.parts
            or "__pycache__" in relative.parts
            or path.suffix in {".pyc", ".pyo"}
        ):
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        rows.append(f"{digest}  {relative.as_posix()}")
    (target / "MANIFEST_SHA256.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", type=Path, default=DEFAULT_TARGET)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    target = args.target.resolve()
    dist = DIST.resolve()
    if dist not in target.parents:
        raise ValueError(f"target must be inside {dist}")
    if target.exists():
        raise FileExistsError(f"target already exists; choose a new --target or remove it manually: {target}")

    target.mkdir(parents=True)
    for relative in FILES:
        copy_relative(ROOT, target, relative)
    for relative in DIRECTORIES:
        shutil.copytree(ROOT / relative, target / relative, ignore=ignore_generated)
    for name in TEST_FILES:
        copy_relative(ROOT, target, f"tests/{name}")

    evidence_target = target / "evidence" / "results"
    evidence_target.mkdir(parents=True)
    for name in EVIDENCE_FILES:
        source = SERVER_EXPORT / "results_tree" / name
        shutil.copy2(source, evidence_target / name)
    shutil.copytree(SERVER_EXPORT / "environment", target / "evidence" / "environment")

    build_manifest(target)
    archive_base = target.parent / f"{target.name}_{date.today():%Y%m%d}"
    archive = Path(shutil.make_archive(str(archive_base), "zip", root_dir=target.parent, base_dir=target.name))
    archive_digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    checksum_path = archive.with_suffix(archive.suffix + ".sha256")
    checksum_path.write_text(f"{archive_digest}  {archive.name}\n", encoding="utf-8")
    print(f"package: {target}")
    print(f"archive: {archive}")
    print(f"checksum: {checksum_path}")
    print(f"files: {sum(1 for item in target.rglob('*') if item.is_file())}")


if __name__ == "__main__":
    main()
