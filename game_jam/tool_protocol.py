"""Qwen2.5-native Hermes tool-call protocol for one environment turn."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .collaboration import AgentAction, FocusUpdate, MessageAction, WorkAction
from .llm_protocol import PatchPayload


TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "update_task",
            "description": "Create, select, keep, release, or complete one public task.",
            "parameters": {
                "type": "object",
                "properties": {
                    "operation": {"type": "string", "enum": ["keep", "create", "claim", "release", "complete"]},
                    "task_id": {"type": "string"},
                    "title": {"type": "string"},
                },
                "required": ["operation", "task_id", "title"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "inspect_state",
            "description": "Inspect one public object without modifying it.",
            "parameters": {
                "type": "object",
                "properties": {"target": {"type": "string"}},
                "required": ["target"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "publish_artifact",
            "description": "Publish one bounded intermediate artifact to the public workspace.",
            "parameters": {
                "type": "object",
                "properties": {
                    "artifact_id": {"type": "string"},
                    "title": {"type": "string"},
                    "content": {"type": "string", "maxLength": 1200},
                    "source_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "maxItems": 12,
                        "description": "Existing public artifact or message IDs only; never agent or task IDs.",
                    },
                },
                "required": ["artifact_id", "title", "content", "source_ids"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "verify_artifact",
            "description": "Check one published artifact and publish a bounded verification result.",
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {"type": "string"},
                    "artifact_id": {"type": "string"},
                    "title": {"type": "string"},
                    "content": {"type": "string", "maxLength": 1200},
                    "source_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": 1,
                        "maxItems": 12,
                        "description": "Existing public artifact or message IDs only; never agent or task IDs.",
                    },
                },
                "required": ["target", "artifact_id", "title", "content", "source_ids"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "patch_game",
            "description": (
                "Apply one to three JSON Patch operations to official_game. "
                "A single replace operation may replace a complete top-level section such as "
                "metadata, resources, nodes, endings, or design_notes."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "operations": {"type": "array", "minItems": 1, "maxItems": 3, "items": {"type": "object"}},
                    "source_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "maxItems": 12,
                        "description": "Existing public artifact or message IDs only; never agent or task IDs.",
                    },
                },
                "required": ["operations", "source_ids"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "send_message",
            "description": "Optionally send one bounded public message.",
            "parameters": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["ask", "reply", "suggest", "broadcast"]},
                    "target_agent": {"type": ["string", "null"]},
                    "content": {"type": "string", "maxLength": 600},
                    "source_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "maxItems": 12,
                        "description": "Existing public artifact or message IDs only; never agent or task IDs.",
                    },
                },
                "required": ["kind", "target_agent", "content", "source_ids"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "finish_turn",
            "description": "Record private memory, confidence, and whether no further work is needed.",
            "parameters": {
                "type": "object",
                "properties": {
                    "state_summary": {"type": "string", "maxLength": 600},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                    "done": {"type": "boolean"},
                },
                "required": ["state_summary", "confidence", "done"],
                "additionalProperties": False,
            },
        },
    },
]


class StrictArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TaskArgs(StrictArgs):
    operation: Literal["keep", "create", "claim", "release", "complete"]
    task_id: str = Field(min_length=1, max_length=80)
    title: str = Field(max_length=160)


class InspectArgs(StrictArgs):
    target: str = Field(min_length=1, max_length=100)


class PublishArgs(StrictArgs):
    artifact_id: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=180)
    content: str = Field(min_length=1, max_length=1200)
    source_ids: tuple[str, ...] = Field(max_length=12)


class VerifyArgs(PublishArgs):
    target: str = Field(min_length=1, max_length=100)


class PatchArgs(StrictArgs):
    operations: tuple[dict[str, Any], ...] = Field(min_length=1, max_length=3)
    source_ids: tuple[str, ...] = Field(max_length=12)


class MessageArgs(StrictArgs):
    kind: Literal["ask", "reply", "suggest", "broadcast"]
    target_agent: str | None
    content: str = Field(min_length=1, max_length=600)
    source_ids: tuple[str, ...] = Field(max_length=12)


class FinishArgs(StrictArgs):
    state_summary: str = Field(max_length=600)
    confidence: float = Field(ge=0, le=1)
    done: bool


ARG_MODELS = {
    "update_task": TaskArgs,
    "inspect_state": InspectArgs,
    "publish_artifact": PublishArgs,
    "verify_artifact": VerifyArgs,
    "patch_game": PatchArgs,
    "send_message": MessageArgs,
    "finish_turn": FinishArgs,
}


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ToolTurnResult:
    action: AgentAction
    calls: tuple[ToolCall, ...]
    warnings: tuple[str, ...]
    valid: bool


TOOL_CALL_PATTERN = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.DOTALL)
TERMINAL_CONTROL_TOKENS = ("<|im_end|>", "<|endoftext|>", "</s>")


def strip_terminal_control_tokens(text: str) -> str:
    candidate = text.strip()
    changed = True
    while changed:
        changed = False
        for token in TERMINAL_CONTROL_TOKENS:
            if candidate.endswith(token):
                candidate = candidate[: -len(token)].rstrip()
                changed = True
    return candidate


def parse_qwen_tool_turn(text: str) -> ToolTurnResult:
    warnings: list[str] = []
    calls: list[ToolCall] = []
    normalized_text = strip_terminal_control_tokens(text)
    blocks = TOOL_CALL_PATTERN.findall(normalized_text)
    if not blocks:
        # Some Qwen/Transformers combinations strip the Hermes wrapper while
        # leaving the function-call JSON intact.  Recover only an exact bare
        # call object; arbitrary prose or embedded JSON remains invalid.
        candidate = normalized_text
        try:
            bare_payload = json.loads(candidate)
        except json.JSONDecodeError:
            bare_payload = None
        if isinstance(bare_payload, dict) and set(bare_payload) == {"name", "arguments"}:
            blocks = [candidate]
            warnings.append("bare_tool_call_recovered")

    for index, block in enumerate(blocks):
        try:
            payload = json.loads(block)
            name = payload["name"]
            arguments = payload["arguments"]
            model = ARG_MODELS[name]
            validated = model.model_validate(arguments).model_dump()
            if name == "patch_game":
                PatchPayload.model_validate({"operations": validated["operations"]})
            calls.append(ToolCall(name, validated))
        except (json.JSONDecodeError, KeyError, TypeError, ValidationError) as error:
            warnings.append(f"invalid_tool_call[{index}]: {error}")

    if not calls:
        warnings.append("no_tool_calls")

    task_calls = [call for call in calls if call.name == "update_task"]
    work_calls = [call for call in calls if call.name in {"inspect_state", "publish_artifact", "verify_artifact", "patch_game"}]
    message_calls = [call for call in calls if call.name == "send_message"]
    finish_calls = [call for call in calls if call.name == "finish_turn"]
    if len(task_calls) > 1:
        warnings.append("multiple_task_calls")
    if len(work_calls) > 1:
        warnings.append("multiple_work_calls")
    if len(message_calls) > 1:
        warnings.append("multiple_message_calls")
    if len(finish_calls) > 1:
        warnings.append("multiple_finish_calls")

    focus = _focus_from_call(task_calls[0]) if len(task_calls) == 1 else FocusUpdate()
    message = _message_from_call(message_calls[0]) if len(message_calls) == 1 else MessageAction()
    finish = finish_calls[0].arguments if len(finish_calls) == 1 else {"state_summary": "", "confidence": 0.0, "done": False}
    if not finish_calls:
        warnings.append("missing_finish_turn")
    if len(work_calls) == 1:
        work = _work_from_call(work_calls[0])
    elif finish["done"]:
        work = WorkAction("pass")
    else:
        work = WorkAction("inspect", target="official_game")
        if not work_calls:
            warnings.append("missing_work_call")
    action = AgentAction(
        focus_update=focus,
        work_action=work,
        message_action=message,
        state_summary=finish["state_summary"],
        confidence=finish["confidence"],
    )
    fatal = "no_tool_calls" in warnings or any(warning.startswith("invalid_tool_call") for warning in warnings) or any(
        warning.startswith("multiple_") for warning in warnings
    )
    return ToolTurnResult(action, tuple(calls), tuple(warnings), not fatal)


def _focus_from_call(call: ToolCall) -> FocusUpdate:
    args = call.arguments
    return FocusUpdate(args["operation"], args["task_id"], args["title"] or None)


def _work_from_call(call: ToolCall) -> WorkAction:
    args = call.arguments
    if call.name == "inspect_state":
        return WorkAction("inspect", target=args["target"])
    if call.name == "publish_artifact":
        return WorkAction(
            "publish",
            source_ids=args["source_ids"],
            payload={"id": args["artifact_id"], "title": args["title"], "content": args["content"]},
        )
    if call.name == "verify_artifact":
        return WorkAction(
            "verify",
            target=args["target"],
            source_ids=args["source_ids"],
            payload={"id": args["artifact_id"], "title": args["title"], "content": args["content"]},
        )
    return WorkAction(
        "edit_final",
        target="official_game",
        source_ids=args["source_ids"],
        payload={"operations": list(args["operations"])},
    )


def _message_from_call(call: ToolCall) -> MessageAction:
    args = call.arguments
    return MessageAction(args["kind"], args["target_agent"], args["content"], args["source_ids"])
