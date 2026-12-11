"""Small bounded tools that cannot expand into an entire game in one call."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .collaboration import AgentAction, CollaborationEnvironment, FocusUpdate, MessageAction, WorkAction
from .tool_protocol import (
    MessageArgs,
    PublishArgs,
    TaskArgs,
    VerifyArgs,
    TOOL_CALL_PATTERN,
    strip_terminal_control_tokens,
)


SOURCE_IDS = {
    "type": "array",
    "items": {"type": "string"},
    "maxItems": 8,
    "description": "Existing public artifact or message IDs only; never agent or task IDs.",
}


def _function(name: str, description: str, properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
                "additionalProperties": False,
            },
        },
    }


GRANULAR_TOOLS = [
    _function(
        "update_task",
        "Create or update one genuinely needed public task; do not duplicate existing tasks.",
        {
            "operation": {"type": "string", "enum": ["keep", "create", "claim", "release", "complete"]},
            "task_id": {"type": "string"},
            "title": {"type": "string", "maxLength": 160},
        },
        ["operation", "task_id", "title"],
    ),
    _function(
        "publish_artifact",
        "Publish one short idea, plan, or draft for another agent to reuse.",
        {
            "artifact_id": {"type": "string"},
            "title": {"type": "string", "maxLength": 120},
            "content": {"type": "string", "maxLength": 600},
            "source_ids": SOURCE_IDS,
        },
        ["artifact_id", "title", "content", "source_ids"],
    ),
    _function(
        "verify_artifact",
        "Check one existing public artifact and publish a short verification result.",
        {
            "target": {"type": "string"},
            "artifact_id": {"type": "string"},
            "title": {"type": "string", "maxLength": 120},
            "content": {"type": "string", "maxLength": 600},
            "source_ids": {**SOURCE_IDS, "minItems": 1},
        },
        ["target", "artifact_id", "title", "content", "source_ids"],
    ),
    _function(
        "send_message",
        "Send one concise question, suggestion, reply, or broadcast when communication is useful.",
        {
            "kind": {"type": "string", "enum": ["ask", "reply", "suggest", "broadcast"]},
            "target_agent": {"type": ["string", "null"]},
            "content": {"type": "string", "maxLength": 400},
            "source_ids": SOURCE_IDS,
        },
        ["kind", "target_agent", "content", "source_ids"],
    ),
    _function(
        "set_game_concept",
        "Replace only the game title, theme, duration, and resource label. Keep the call concise.",
        {
            "title": {"type": "string", "maxLength": 80},
            "theme": {"type": "string", "maxLength": 120},
            "estimated_minutes": {"type": "integer", "minimum": 1, "maximum": 20},
            "resource_label": {"type": "string", "maxLength": 40},
            "source_ids": SOURCE_IDS,
        },
        ["title", "theme", "estimated_minutes", "resource_label"],
    ),
    _function(
        "edit_scene",
        "Edit exactly one fixed scene and its two choices; never output other scenes or the whole game.",
        {
            "scene_id": {"type": "string", "enum": ["start", "crossroads"]},
            "text": {"type": "string", "maxLength": 320},
            "primary_choice_text": {"type": "string", "maxLength": 120},
            "primary_energy_delta": {"type": "integer", "minimum": -5, "maximum": 5},
            "retreat_choice_text": {"type": "string", "maxLength": 120},
            "retreat_energy_delta": {"type": "integer", "minimum": -5, "maximum": 5},
            "source_ids": SOURCE_IDS,
        },
        [
            "scene_id", "text", "primary_choice_text", "primary_energy_delta",
            "retreat_choice_text", "retreat_energy_delta",
        ],
    ),
    _function(
        "edit_ending",
        "Edit exactly one fixed ending; never output the whole game.",
        {
            "ending_id": {"type": "string", "enum": ["success", "retreat"]},
            "title": {"type": "string", "maxLength": 80},
            "text": {"type": "string", "maxLength": 320},
            "source_ids": SOURCE_IDS,
        },
        ["ending_id", "title", "text"],
    ),
    _function(
        "add_design_note",
        "Add one short design rationale linked to public evidence when available.",
        {
            "constraint": {"type": "string", "maxLength": 240},
            "source_ids": SOURCE_IDS,
        },
        ["constraint"],
    ),
]


class StrictArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConceptArgs(StrictArgs):
    title: str = Field(min_length=1, max_length=80)
    theme: str = Field(min_length=1, max_length=120)
    estimated_minutes: int = Field(ge=1, le=20)
    resource_label: str = Field(min_length=1, max_length=40)
    source_ids: tuple[str, ...] = Field(default=(), max_length=8)


class SceneArgs(StrictArgs):
    scene_id: Literal["start", "crossroads"]
    text: str = Field(min_length=1, max_length=320)
    primary_choice_text: str = Field(min_length=1, max_length=120)
    primary_energy_delta: int = Field(ge=-5, le=5)
    retreat_choice_text: str = Field(min_length=1, max_length=120)
    retreat_energy_delta: int = Field(ge=-5, le=5)
    source_ids: tuple[str, ...] = Field(default=(), max_length=8)


class EndingArgs(StrictArgs):
    ending_id: Literal["success", "retreat"]
    title: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=320)
    source_ids: tuple[str, ...] = Field(default=(), max_length=8)


class DesignNoteArgs(StrictArgs):
    constraint: str = Field(min_length=1, max_length=240)
    source_ids: tuple[str, ...] = Field(default=(), max_length=8)


ARG_MODELS = {
    "update_task": TaskArgs,
    "publish_artifact": PublishArgs,
    "verify_artifact": VerifyArgs,
    "send_message": MessageArgs,
    "set_game_concept": ConceptArgs,
    "edit_scene": SceneArgs,
    "edit_ending": EndingArgs,
    "add_design_note": DesignNoteArgs,
}


@dataclass(frozen=True)
class GranularCall:
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class GranularParseResult:
    valid: bool
    call: GranularCall | None
    warnings: tuple[str, ...]


def parse_granular_call(text: str) -> GranularParseResult:
    warnings: list[str] = []
    normalized = strip_terminal_control_tokens(text)
    blocks = TOOL_CALL_PATTERN.findall(normalized)
    if not blocks:
        try:
            payload = json.loads(normalized)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, dict) and set(payload) == {"name", "arguments"}:
            blocks = [normalized]
            warnings.append("bare_tool_call_recovered")
    if len(blocks) != 1:
        warnings.append(f"expected_one_tool_call:received={len(blocks)}")
        return GranularParseResult(False, None, tuple(warnings))
    try:
        payload = json.loads(blocks[0])
        name = payload["name"]
        model = ARG_MODELS[name]
        arguments = model.model_validate(payload["arguments"]).model_dump()
    except (json.JSONDecodeError, KeyError, TypeError, ValidationError) as error:
        warnings.append(f"invalid_tool_call:{error}")
        return GranularParseResult(False, None, tuple(warnings))
    return GranularParseResult(True, GranularCall(name, arguments), tuple(warnings))


def granular_call_to_action(
    call: GranularCall,
    env: CollaborationEnvironment,
    *,
    agent_id: str,
    round_no: int,
) -> AgentAction:
    args = call.arguments
    if call.name == "update_task":
        return AgentAction(
            focus_update=FocusUpdate(args["operation"], args["task_id"], args["title"] or None),
            work_action=WorkAction("pass"),
        )
    if call.name == "publish_artifact":
        return AgentAction(work_action=WorkAction(
            "publish",
            source_ids=args["source_ids"],
            payload={"id": args["artifact_id"], "title": args["title"], "content": args["content"]},
        ))
    if call.name == "verify_artifact":
        return AgentAction(work_action=WorkAction(
            "verify",
            target=args["target"],
            source_ids=args["source_ids"],
            payload={"id": args["artifact_id"], "title": args["title"], "content": args["content"]},
        ))
    if call.name == "send_message":
        return AgentAction(
            work_action=WorkAction("pass"),
            message_action=MessageAction(args["kind"], args["target_agent"], args["content"], args["source_ids"]),
        )
    if call.name == "set_game_concept":
        operations = [
            {"op": "replace", "path": "/metadata", "value": {
                "title": args["title"],
                "theme": args["theme"],
                "estimated_minutes": args["estimated_minutes"],
            }},
            {"op": "replace", "path": "/resources/0/label", "value": args["resource_label"]},
        ]
    elif call.name == "edit_scene":
        index = 0 if args["scene_id"] == "start" else 1
        primary_target = (
            {"type": "node", "id": "crossroads"}
            if args["scene_id"] == "start"
            else {"type": "ending", "id": "success"}
        )
        scene = {
            "id": args["scene_id"],
            "text": args["text"],
            "choices": [
                {
                    "id": f"{args['scene_id']}_primary",
                    "text": args["primary_choice_text"],
                    "effects": {"energy": args["primary_energy_delta"] or 1},
                    "next": primary_target,
                },
                {
                    "id": f"{args['scene_id']}_retreat",
                    "text": args["retreat_choice_text"],
                    "effects": {"energy": args["retreat_energy_delta"] or 1},
                    "next": {"type": "ending", "id": "retreat"},
                },
            ],
        }
        operations = [{"op": "replace", "path": f"/nodes/{index}", "value": scene}]
    elif call.name == "edit_ending":
        index = 0 if args["ending_id"] == "success" else 1
        operations = [{"op": "replace", "path": f"/endings/{index}", "value": {
            "id": args["ending_id"], "title": args["title"], "text": args["text"],
        }}]
    else:
        # game.schema.json evidence_ids refer to in-game content IDs.  Public
        # artifact/message provenance remains in WorkAction.source_ids.
        evidence_ids = ["start"]
        operations = [{"op": "add", "path": "/design_notes/-", "value": {
            "constraint": args["constraint"], "evidence_ids": evidence_ids,
        }}]
    return AgentAction(work_action=WorkAction(
        "edit_final",
        target="official_game",
        source_ids=args["source_ids"],
        payload={"operations": operations},
    ))

