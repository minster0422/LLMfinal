"""One observation, one native tool call, one immediately applicable action."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .collaboration import AgentAction, FocusUpdate, MessageAction, WorkAction
from .diagnostic import ProviderResponse
from .tool_protocol import TOOLS, ToolCall, parse_qwen_tool_turn


SINGLE_STEP_TOOL_NAMES = {
    "update_task",
    "publish_artifact",
    "verify_artifact",
    "patch_game",
    "send_message",
}
SINGLE_STEP_TOOLS = [
    tool for tool in TOOLS if tool["function"]["name"] in SINGLE_STEP_TOOL_NAMES
]


@dataclass(frozen=True)
class SingleStepResult:
    valid: bool
    action: AgentAction | None
    call: ToolCall | None
    warnings: tuple[str, ...]
    raw_output: str
    input_tokens: int
    output_tokens: int


def parse_single_step(
    response: ProviderResponse,
) -> SingleStepResult:
    parsed = parse_qwen_tool_turn(response.text)
    warnings = list(parsed.warnings)
    if len(parsed.calls) != 1:
        warnings.append(f"expected_one_tool_call:received={len(parsed.calls)}")
        return SingleStepResult(
            False, None, None, tuple(warnings), response.text,
            response.input_tokens, response.output_tokens,
        )
    call = parsed.calls[0]
    if call.name not in SINGLE_STEP_TOOL_NAMES:
        warnings.append(f"tool_not_available_in_single_step:{call.name}")
        return SingleStepResult(
            False, None, call, tuple(warnings), response.text,
            response.input_tokens, response.output_tokens,
        )
    action = _call_to_action(call, parsed.action)
    return SingleStepResult(
        True, action, call, tuple(warnings), response.text,
        response.input_tokens, response.output_tokens,
    )


def execute_single_step(provider: Any, messages: list[dict[str, str]]) -> SingleStepResult:
    return parse_single_step(provider.generate(messages))


def _call_to_action(call: ToolCall, parsed_action: AgentAction) -> AgentAction:
    if call.name == "update_task":
        return AgentAction(focus_update=parsed_action.focus_update, work_action=WorkAction("pass"))
    if call.name == "send_message":
        return AgentAction(work_action=WorkAction("pass"), message_action=parsed_action.message_action)
    return AgentAction(work_action=parsed_action.work_action)

