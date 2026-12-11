from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

from game_jam.granular_tools import GRANULAR_TOOLS
from game_jam.qwen_tool_adapter import QwenNativeToolProvider
from run_game_jam_granular_pilot import run_granular_pilot


FIXED_ROLE_NAMES = {
    "agent-a": {
        "set_game_concept",
        "edit_scene",
        "update_task",
        "publish_artifact",
        "send_message",
    },
    "agent-b": {
        "edit_ending",
        "add_design_note",
        "update_task",
        "publish_artifact",
        "verify_artifact",
        "send_message",
    },
}

FIXED_ROLE_INSTRUCTIONS = {
    "agent-a": "고정 역할: 게임 콘셉트와 두 장면을 담당한다.",
    "agent-b": "고정 역할: 두 엔딩과 결과 검토를 담당한다.",
}


def fixed_role_filter(agent_id: str, tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    allowed = FIXED_ROLE_NAMES[agent_id]
    return [tool for tool in tools if tool["function"]["name"] in allowed]


def condition_config(condition: str, max_activations: int) -> dict[str, Any]:
    if condition == "solo":
        agent_ids = ("agent-solo",)
        return {
            "agent_ids": agent_ids,
            "rounds": max_activations,
            "condition": "solo",
        }
    if condition == "fixed_roles":
        agent_ids = ("agent-a", "agent-b")
        return {
            "agent_ids": agent_ids,
            "rounds": math.ceil(max_activations / len(agent_ids)),
            "condition": "fixed_roles",
            "tool_filter": fixed_role_filter,
            "role_instructions": FIXED_ROLE_INSTRUCTIONS,
        }
    if condition == "free_organization":
        agent_ids = ("agent-a", "agent-b")
        return {
            "agent_ids": agent_ids,
            "rounds": math.ceil(max_activations / len(agent_ids)),
            "condition": "free_organization",
        }
    raise ValueError(f"unknown condition: {condition}")


def summarize(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for result in results:
        metrics = result["metrics"]
        rows.append({
            "condition": result["run"]["condition"],
            "seed": result["run"]["seed"],
            "completed": result["run"]["completion_reason"].startswith("goal_reached"),
            "valid": metrics["official_game_valid"],
            "calls": metrics["attempted_steps"],
            "invalid_calls": metrics["invalid_step_count"],
            "input_tokens": metrics["total_input_tokens"],
            "output_tokens": metrics["total_output_tokens"],
            "elapsed_seconds": result["run"]["elapsed_seconds"],
            "remaining_placeholders": metrics["placeholder_count"],
            "messages": metrics["message_count"],
            "collaboration_events": metrics["collaboration_event_count"],
            "tool_counts": metrics["tool_counts"],
        })
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="Fair solo, fixed-role, and free-organization comparison")
    parser.add_argument("--model", required=True)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--dtype", choices=("auto", "bfloat16", "float16", "float32"), default="bfloat16")
    parser.add_argument("--quantization", choices=("none", "4bit", "8bit"), default="4bit")
    parser.add_argument("--cache-dir")
    parser.add_argument("--max-input-tokens", type=int, default=6144)
    parser.add_argument("--max-output-tokens", type=int, default=300)
    parser.add_argument("--max-activations", type=int, default=20)
    parser.add_argument("--seeds", type=int, nargs="+", default=[20261129, 20261130, 20261201])
    parser.add_argument(
        "--condition-order",
        choices=("solo", "fixed_roles", "free_organization"),
        nargs="+",
        default=["solo", "fixed_roles", "free_organization"],
    )
    parser.add_argument("--output", default="granular_comparison_20261129.json")
    args = parser.parse_args()

    provider = QwenNativeToolProvider(
        model=args.model,
        device=args.device,
        dtype=args.dtype,
        quantization=args.quantization,
        cache_dir=args.cache_dir,
        max_input_tokens=args.max_input_tokens,
        max_output_tokens=args.max_output_tokens,
        tools=GRANULAR_TOOLS,
    )

    results: list[dict[str, Any]] = []
    for seed in args.seeds:
        for condition in args.condition_order:
            config = condition_config(condition, args.max_activations)

            def progress(step: dict[str, Any], *, condition: str = condition, seed: int = seed) -> None:
                print(json.dumps({
                    "condition": condition,
                    "seed": seed,
                    "round": step["round"],
                    "agent": step["agent_id"],
                    "tool": step.get("tool"),
                    "valid": step["valid"],
                    "placeholders": step.get("placeholder_count_after", step.get("placeholder_count_before")),
                }, ensure_ascii=False), flush=True)

            result = run_granular_pilot(provider, seed=seed, on_step=progress, **config)
            results.append(result)

    payload = {
        "experiment": {
            "model": args.model,
            "max_activations_per_run": args.max_activations,
            "seeds": args.seeds,
            "conditions": args.condition_order,
            "fixed_roles": FIXED_ROLE_INSTRUCTIONS,
        },
        "summary": summarize(results),
        "runs": results,
    }
    output = Path(args.output).resolve()
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"saved": str(output), "summary": payload["summary"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
