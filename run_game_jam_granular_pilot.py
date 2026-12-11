from __future__ import annotations

import argparse
import json
import random
import time
from collections import Counter
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable

from game_jam.action_guard import guard_action
from game_jam.collaboration import CollaborationEnvironment
from game_jam.granular_prompt import build_granular_messages
from game_jam.granular_tools import GRANULAR_TOOLS, granular_call_to_action, parse_granular_call
from game_jam.llm_protocol import build_observation
from game_jam.qwen_tool_adapter import QwenNativeToolProvider
from game_jam.starter_game import PLACEHOLDER_MARKERS, new_starter_game, placeholder_count
from game_jam.validator import validate_game


MISSION = {
    "goal": "유효한 스타터 게임을 독창적이고 일관된 선택형 게임으로 함께 개선한다.",
    "success": [
        "모든 placeholder 문구 제거",
        "제목, 주제, 두 장면과 두 엔딩의 내용이 일관됨",
        "공개 산출물이나 메시지가 유용하면 source_ids로 재사용",
        "게임 검증 상태를 계속 valid로 유지",
    ],
    "fixed_structure": {
        "resource_id": "energy",
        "scene_ids": ["start", "crossroads"],
        "ending_ids": ["success", "retreat"],
    },
}


def validation_payload(report: Any) -> dict[str, Any]:
    payload = asdict(report)
    payload["reachable_nodes"] = sorted(payload["reachable_nodes"])
    payload["reachable_endings"] = sorted(payload["reachable_endings"])
    return payload


def compact_observation(observation: dict[str, Any]) -> dict[str, Any]:
    compacted = dict(observation)
    artifacts = list(compacted.get("public_artifacts", []))
    if len(artifacts) > 6:
        compacted["archived_artifact_catalog"] = [
            {"id": item["id"], "title": item["title"], "created_by": item["created_by"], "kind": item["kind"]}
            for item in artifacts[:-6]
        ]
        compacted["public_artifacts"] = artifacts[-6:]
    messages = list(compacted.get("visible_messages", []))
    if len(messages) > 8:
        compacted["archived_message_catalog"] = [
            {"id": item["id"], "type": item["type"], "sender": item["sender"], "target_agent": item["target_agent"]}
            for item in messages[:-8]
        ]
        compacted["visible_messages"] = messages[-8:]
    return compacted


def remaining_placeholders(game: dict[str, Any]) -> list[str]:
    text = repr(game)
    return [marker for marker in PLACEHOLDER_MARKERS if marker in text]


def available_tools_for_game(game: dict[str, Any], *, has_artifacts: bool) -> list[dict[str, Any]]:
    remaining = set(remaining_placeholders(game))
    names = {"update_task", "publish_artifact", "send_message", "add_design_note"}
    if has_artifacts:
        names.add("verify_artifact")
    if remaining & {"Untitled Team Game", "Replace this placeholder theme"}:
        names.add("set_game_concept")
    if remaining & {"Replace this opening scene.", "Replace this decisive scene."}:
        names.add("edit_scene")
    if remaining & {
        "Placeholder Success", "Replace this success ending.",
        "Placeholder Retreat", "Replace this retreat ending.",
    }:
        names.add("edit_ending")
    return [tool for tool in GRANULAR_TOOLS if tool["function"]["name"] in names]


def available_tools(env: CollaborationEnvironment) -> list[dict[str, Any]]:
    return available_tools_for_game(env.official_game, has_artifacts=bool(env.artifacts))


def run_granular_pilot(
    provider: Any,
    *,
    rounds: int = 10,
    seed: int = 20261129,
    agent_ids: tuple[str, ...] = ("agent-a", "agent-b"),
    condition: str = "free_organization",
    shared_visibility: str = "live",
    tool_filter: Callable[[str, list[dict[str, Any]]], list[dict[str, Any]]] | None = None,
    role_instructions: dict[str, str] | None = None,
    on_step: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    if shared_visibility not in {"live", "round_delayed"}:
        raise ValueError(f"unknown shared_visibility: {shared_visibility}")
    env = CollaborationEnvironment(agent_ids, initial_game=new_starter_game())
    memories = {agent_id: "" for agent_id in agent_ids}
    rng = random.Random(seed)
    steps: list[dict[str, Any]] = []
    tool_counts: Counter[str] = Counter()
    total_input_tokens = 0
    total_output_tokens = 0
    stopped_reason: str | None = None
    completion_reason: str | None = None
    started = time.perf_counter()

    for round_no in range(1, rounds + 1):
        round_game_snapshot = deepcopy(env.official_game)
        order = list(agent_ids)
        rng.shuffle(order)
        for agent_id in order:
            visible_game = env.official_game if shared_visibility == "live" else round_game_snapshot
            observation = build_observation(
                env,
                agent_id=agent_id,
                round_no=round_no,
                round_limit=rounds,
                mission=MISSION,
                private_memory=memories[agent_id],
            )
            observation["official_game"] = deepcopy(visible_game)
            observation["official_game_validation"] = validation_payload(validate_game(visible_game))
            observation["remaining_placeholders"] = remaining_placeholders(visible_game)
            step_tools = available_tools_for_game(visible_game, has_artifacts=bool(env.artifacts))
            if tool_filter is not None:
                step_tools = tool_filter(agent_id, step_tools)
            if role_instructions and agent_id in role_instructions:
                observation["assigned_role"] = role_instructions[agent_id]
            observation["available_tools"] = [tool["function"]["name"] for tool in step_tools]
            observation = compact_observation(observation)
            step_started = time.perf_counter()
            try:
                if hasattr(provider, "tools"):
                    provider.tools = step_tools
                response = provider.generate(build_granular_messages(observation))
            except Exception as error:
                stopped_reason = f"provider_error:{round_no}:{agent_id}:{type(error).__name__}:{error}"
                record = {
                    "round": round_no, "agent_id": agent_id, "valid": False,
                    "warnings": (stopped_reason,), "tool": None, "raw_output": "",
                    "input_tokens": 0, "output_tokens": 0,
                    "elapsed_seconds": round(time.perf_counter() - step_started, 3),
                }
                steps.append(record)
                if on_step:
                    on_step(record)
                break

            parsed = parse_granular_call(response.text)
            total_input_tokens += response.input_tokens
            total_output_tokens += response.output_tokens
            accepted_call = parsed.call
            accepted_valid = parsed.valid
            accepted_warnings = list(parsed.warnings)
            if accepted_call is not None and accepted_call.name not in observation["available_tools"]:
                accepted_valid = False
                accepted_warnings.append(f"tool_not_available:{accepted_call.name}")
            record = {
                "round": round_no,
                "agent_id": agent_id,
                "valid": accepted_valid,
                "warnings": tuple(accepted_warnings),
                "tool": accepted_call.name if accepted_call else None,
                "arguments": accepted_call.arguments if accepted_call else None,
                "raw_output": response.text,
                "input_tokens": response.input_tokens,
                "output_tokens": response.output_tokens,
                "elapsed_seconds": round(time.perf_counter() - step_started, 3),
                "placeholder_count_before": placeholder_count(env.official_game),
                "available_tools": observation["available_tools"],
            }
            steps.append(record)
            if not accepted_valid or accepted_call is None:
                if on_step:
                    on_step(record)
                continue

            action = granular_call_to_action(accepted_call, env, agent_id=agent_id, round_no=round_no)
            guarded = guard_action(env, action, agent_id=agent_id, round_no=round_no)
            record["normalization_warnings"] = guarded.warnings
            record["applied_action"] = asdict(guarded.action)
            try:
                env.apply_action(round_no, agent_id, guarded.action)
            except ValueError as error:
                record["environment_error"] = str(error)
                if on_step:
                    on_step(record)
                continue

            tool_counts[accepted_call.name] += 1
            record["placeholder_count_after"] = placeholder_count(env.official_game)
            record["goal_reached"] = (
                record["placeholder_count_after"] == 0
                and validate_game(env.official_game).valid
            )
            memories[agent_id] = f"last_tool={accepted_call.name}; warnings={guarded.warnings or 'none'}"
            if on_step:
                on_step(record)
            if record["goal_reached"]:
                completion_reason = f"goal_reached:round={round_no}:agent={agent_id}"
                break
        if stopped_reason or completion_reason:
            break

    assessment = env.assess()
    final_validation = validate_game(env.official_game)
    return {
        "run": {
            "architecture": "granular_tools_valid_starter_immediate_apply",
            "condition": condition,
            "shared_visibility": shared_visibility,
            "model_calls_are_retried": False,
            "seed": seed,
            "round_limit": rounds,
            "agent_ids": agent_ids,
            "elapsed_seconds": round(time.perf_counter() - started, 3),
            "stopped_reason": stopped_reason,
            "completion_reason": completion_reason or "round_limit",
        },
        "mission": MISSION,
        "metrics": {
            "attempted_steps": len(steps),
            "applied_steps": sum(1 for step in steps if step["valid"] and "environment_error" not in step),
            "invalid_step_count": sum(1 for step in steps if not step["valid"]),
            "environment_error_count": sum(1 for step in steps if "environment_error" in step),
            "normalized_step_count": sum(1 for step in steps if step.get("normalization_warnings")),
            "total_input_tokens": total_input_tokens,
            "total_output_tokens": total_output_tokens,
            "tool_counts": dict(tool_counts),
            "task_count": len(env.tasks),
            "artifact_count": len(env.artifacts),
            "message_count": len(env.messages),
            "collaboration_event_count": len(assessment.collaboration_events),
            "placeholder_count": placeholder_count(env.official_game),
            "official_game_valid": final_validation.valid,
        },
        "steps": steps,
        "tasks": [asdict(task) for task in env.tasks.values()],
        "artifacts": [asdict(artifact) for artifact in env.artifacts.values()],
        "messages": [asdict(message) for message in env.messages.values()],
        "events": [asdict(event) for event in env.events],
        "collaboration_events": [asdict(event) for event in assessment.collaboration_events],
        "official_game": env.official_game,
        "validation": validation_payload(final_validation),
        "unused_artifact_ids": assessment.unused_artifact_ids,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Granular-tool self-organizing agent pilot")
    parser.add_argument("--model", required=True)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--dtype", choices=("auto", "bfloat16", "float16", "float32"), default="bfloat16")
    parser.add_argument("--quantization", choices=("none", "4bit", "8bit"), default="4bit")
    parser.add_argument("--cache-dir")
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--seed", type=int, default=20261129)
    parser.add_argument("--max-input-tokens", type=int, default=6144)
    parser.add_argument("--max-output-tokens", type=int, default=300)
    parser.add_argument("--output", default="granular_free_pilot_20261129.json")
    parser.add_argument("--trace", default="granular_free_pilot_20261129.jsonl")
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
    trace_path = Path(args.trace).resolve()
    trace_path.write_text("", encoding="utf-8")

    def checkpoint(step: dict[str, Any]) -> None:
        with trace_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(step, ensure_ascii=False) + "\n")
        print(json.dumps({
            "progress": f"round={step['round']} agent={step['agent_id']}",
            "valid": step["valid"],
            "tool": step.get("tool"),
            "tokens": step.get("output_tokens"),
            "placeholders": step.get("placeholder_count_after", step.get("placeholder_count_before")),
            "warnings": step.get("warnings", ()),
            "normalization_warnings": step.get("normalization_warnings", ()),
        }, ensure_ascii=False), flush=True)

    result = run_granular_pilot(provider, rounds=args.rounds, seed=args.seed, on_step=checkpoint)
    output_path = Path(args.output).resolve()
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "saved": str(output_path),
        "trace_saved": str(trace_path),
        "stopped_reason": result["run"]["stopped_reason"],
        **result["metrics"],
    }, ensure_ascii=False, indent=2))
    return 0 if result["run"]["stopped_reason"] is None else 1


if __name__ == "__main__":
    raise SystemExit(main())

