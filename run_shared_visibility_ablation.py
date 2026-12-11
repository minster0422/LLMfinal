from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from game_jam.granular_tools import GRANULAR_TOOLS
from game_jam.qwen_tool_adapter import QwenNativeToolProvider
from run_game_jam_granular_pilot import run_granular_pilot


def summarize(result: dict[str, Any]) -> dict[str, Any]:
    metrics = result["metrics"]
    return {
        "condition": result["run"]["condition"],
        "shared_visibility": result["run"]["shared_visibility"],
        "seed": result["run"]["seed"],
        "completed": result["run"]["completion_reason"].startswith("goal_reached"),
        "valid": metrics["official_game_valid"],
        "calls": metrics["attempted_steps"],
        "invalid_calls": metrics["invalid_step_count"],
        "input_tokens": metrics["total_input_tokens"],
        "output_tokens": metrics["total_output_tokens"],
        "elapsed_seconds": result["run"]["elapsed_seconds"],
        "remaining_placeholders": metrics["placeholder_count"],
        "tool_counts": metrics["tool_counts"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Shared-state visibility ablation")
    parser.add_argument("--model", required=True)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--dtype", choices=("auto", "bfloat16", "float16", "float32"), default="bfloat16")
    parser.add_argument("--quantization", choices=("none", "4bit", "8bit"), default="4bit")
    parser.add_argument("--cache-dir")
    parser.add_argument("--max-input-tokens", type=int, default=4096)
    parser.add_argument("--max-output-tokens", type=int, default=300)
    parser.add_argument("--max-activations", type=int, default=12)
    parser.add_argument("--seeds", type=int, nargs="+", default=[20261201, 20261202])
    parser.add_argument("--output", default="shared_visibility_ablation_20261129.json")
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
    orders = (("live", "round_delayed"), ("round_delayed", "live"))
    for index, seed in enumerate(args.seeds):
        for visibility in orders[index % len(orders)]:
            def progress(step: dict[str, Any], *, visibility: str = visibility, seed: int = seed) -> None:
                print(json.dumps({
                    "visibility": visibility,
                    "seed": seed,
                    "round": step["round"],
                    "agent": step["agent_id"],
                    "tool": step.get("tool"),
                    "valid": step["valid"],
                    "placeholders": step.get("placeholder_count_after", step.get("placeholder_count_before")),
                }, ensure_ascii=False), flush=True)

            result = run_granular_pilot(
                provider,
                rounds=(args.max_activations + 1) // 2,
                seed=seed,
                agent_ids=("agent-a", "agent-b"),
                condition=f"free_{visibility}",
                shared_visibility=visibility,
                on_step=progress,
            )
            results.append(result)

    payload = {
        "experiment": {
            "model": args.model,
            "seeds": args.seeds,
            "max_activations_per_run": args.max_activations,
            "visibility_conditions": ["live", "round_delayed"],
            "order_balanced": True,
        },
        "summary": [summarize(result) for result in results],
        "runs": results,
    }
    output = Path(args.output).resolve()
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"saved": str(output), "summary": payload["summary"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
