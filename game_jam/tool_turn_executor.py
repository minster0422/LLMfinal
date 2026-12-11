"""Execute one environment turn through a standard sequential tool loop."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Protocol

from .collaboration import AgentAction, FocusUpdate, MessageAction, WorkAction
from .diagnostic import ProviderResponse
from .tool_protocol import ToolCall, parse_qwen_tool_turn


class ToolProvider(Protocol):
    def generate(self, messages: list[dict[str, Any]]) -> ProviderResponse: ...


@dataclass(frozen=True)
class ToolStep:
    index: int
    raw_output: str
    calls: tuple[ToolCall, ...]
    input_tokens: int
    output_tokens: int
    elapsed_seconds: float


@dataclass(frozen=True)
class ToolTurnExecution:
    valid: bool
    action: AgentAction | None
    steps: tuple[ToolStep, ...]
    errors: tuple[str, ...]
    input_tokens: int
    output_tokens: int
    elapsed_seconds: float


def execute_tool_turn(
    provider: ToolProvider,
    messages: list[dict[str, Any]],
    *,
    max_generations: int = 5,
) -> ToolTurnExecution:
    """Collect one focus, work, message and finish decision.

    Tool requests are acknowledged but the environment action is applied only
    after ``finish_turn``.  This keeps a turn atomic while following the native
    assistant -> tool -> assistant protocol expected by Qwen.
    """
    history = [dict(message) for message in messages]
    steps: list[ToolStep] = []
    errors: list[str] = []
    focus: FocusUpdate | None = None
    inspection_work: WorkAction | None = None
    mutation_work: WorkAction | None = None
    message: MessageAction | None = None
    finish: dict[str, Any] | None = None
    started = time.perf_counter()

    for step_index in range(1, max_generations + 1):
        step_started = time.perf_counter()
        response = provider.generate(history)
        parsed = parse_qwen_tool_turn(response.text)
        steps.append(ToolStep(
            index=step_index,
            raw_output=response.text,
            calls=parsed.calls,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            elapsed_seconds=round(time.perf_counter() - step_started, 3),
        ))
        if not parsed.valid or not parsed.calls:
            errors.extend(parsed.warnings or ("no_valid_tool_call",))
            break

        assistant_calls = [
            {"type": "function", "function": {"name": call.name, "arguments": call.arguments}}
            for call in parsed.calls
        ]
        history.append({"role": "assistant", "tool_calls": assistant_calls})

        for call in parsed.calls:
            category = _category(call.name)
            if category == "focus":
                if focus is not None:
                    errors.append("duplicate_focus_call")
                    break
                focus = parsed.action.focus_update
            elif category == "work":
                if call.name == "inspect_state":
                    if inspection_work is not None:
                        errors.append("duplicate_inspect_call")
                        break
                    inspection_work = parsed.action.work_action
                else:
                    if mutation_work is not None:
                        errors.append(
                            f"duplicate_mutating_work_call:{mutation_work.type}->{parsed.action.work_action.type}"
                        )
                        break
                    mutation_work = parsed.action.work_action
            elif category == "message":
                if message is not None:
                    errors.append("duplicate_message_call")
                    break
                message = parsed.action.message_action
            else:
                if finish is not None:
                    errors.append("duplicate_finish_call")
                    break
                finish = call.arguments

            remaining = []
            if mutation_work is None:
                if inspection_work is None:
                    remaining.append("inspect_state or one mutating work tool")
                else:
                    remaining.append("one mutating work tool or finish_turn")
            if finish is None:
                remaining.append("finish_turn")
            tool_result = {
                "accepted": True,
                "recorded": call.name,
                "remaining_protocol": remaining,
            }
            history.append({
                "role": "tool",
                "name": call.name,
                "content": json.dumps(tool_result, ensure_ascii=False),
            })
        if errors:
            break
        if finish is not None:
            selected_work = mutation_work or inspection_work
            if selected_work is None and finish["done"]:
                selected_work = WorkAction("pass")
            elif selected_work is None:
                errors.append("finish_without_work")
            break

    if finish is None and not errors:
        errors.append("generation_limit_before_finish")
    action = None
    selected_work = mutation_work or inspection_work
    if selected_work is None and finish is not None and finish["done"]:
        selected_work = WorkAction("pass")
    if not errors and finish is not None and selected_work is not None:
        action = AgentAction(
            focus_update=focus or FocusUpdate(),
            work_action=selected_work,
            message_action=message or MessageAction(),
            state_summary=finish["state_summary"],
            confidence=finish["confidence"],
        )
    return ToolTurnExecution(
        valid=action is not None,
        action=action,
        steps=tuple(steps),
        errors=tuple(errors),
        input_tokens=sum(step.input_tokens for step in steps),
        output_tokens=sum(step.output_tokens for step in steps),
        elapsed_seconds=round(time.perf_counter() - started, 3),
    )


def _category(name: str) -> str:
    if name == "update_task":
        return "focus"
    if name in {"inspect_state", "publish_artifact", "verify_artifact", "patch_game"}:
        return "work"
    if name == "send_message":
        return "message"
    return "finish"

