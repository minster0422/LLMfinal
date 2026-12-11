"""Recoverable boundary between untrusted LLM actions and the environment."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, replace

from .collaboration import (
    AgentAction,
    CollaborationEnvironment,
    FocusUpdate,
    MessageAction,
    WorkAction,
    apply_json_patch,
)


@dataclass(frozen=True)
class GuardedAction:
    action: AgentAction
    warnings: tuple[str, ...]


def guard_action(
    env: CollaborationEnvironment,
    action: AgentAction,
    *,
    agent_id: str,
    round_no: int,
) -> GuardedAction:
    """Make only mechanical safety repairs and report every repair.

    Semantic content is never rewritten.  Invalid references are dropped,
    impossible focus/message operations become no-ops, duplicate artifact IDs
    receive a deterministic suffix, and invalid patches become read-only
    inspections.  All such events remain visible in the experiment log.
    """
    warnings: list[str] = []
    focus = _guard_focus(env, action.focus_update, agent_id, warnings)

    known_before = set(env.artifacts) | set(env.messages)
    work_sources = _filter_sources(action.work_action.source_ids, known_before, "work", warnings)
    work = replace(action.work_action, source_ids=work_sources)
    work = _guard_work(env, work, agent_id, round_no, warnings)

    known_for_message = set(known_before)
    if work.type in {"publish", "verify"} and isinstance(work.payload, dict):
        artifact_id = work.payload.get("id")
        if artifact_id:
            known_for_message.add(str(artifact_id))
    message_sources = _filter_sources(action.message_action.source_ids, known_for_message, "message", warnings)
    message = replace(action.message_action, source_ids=message_sources)
    message = _guard_message(env, message, agent_id, warnings)

    return GuardedAction(
        AgentAction(
            focus_update=focus,
            work_action=work,
            message_action=message,
            state_summary=action.state_summary,
            confidence=action.confidence,
        ),
        tuple(warnings),
    )


def _filter_sources(
    source_ids: tuple[str, ...],
    known: set[str],
    label: str,
    warnings: list[str],
) -> tuple[str, ...]:
    valid = tuple(source_id for source_id in source_ids if source_id in known)
    dropped = tuple(source_id for source_id in source_ids if source_id not in known)
    if dropped:
        warnings.append(f"dropped_unknown_{label}_sources:{','.join(dropped)}")
    return valid


def _guard_focus(
    env: CollaborationEnvironment,
    focus: FocusUpdate,
    agent_id: str,
    warnings: list[str],
) -> FocusUpdate:
    if focus.operation in {"none", "create"}:
        if focus.operation == "create" and focus.task_id in env.tasks:
            warnings.append(f"focus_create_duplicate_noop:{focus.task_id}")
            return FocusUpdate()
        return focus
    task = env.tasks.get(focus.task_id or "")
    if task is None:
        warnings.append(f"focus_unknown_task_noop:{focus.task_id}")
        return FocusUpdate()
    if focus.operation == "claim" and task.status == "complete":
        warnings.append(f"focus_claim_completed_noop:{focus.task_id}")
        return FocusUpdate()
    if focus.operation == "release" and task.assignee != agent_id:
        warnings.append(f"focus_release_not_assignee_noop:{focus.task_id}")
        return FocusUpdate()
    if focus.operation == "complete" and task.assignee not in {None, agent_id}:
        warnings.append(f"focus_complete_not_assignee_noop:{focus.task_id}")
        return FocusUpdate()
    return focus


def _guard_work(
    env: CollaborationEnvironment,
    work: WorkAction,
    agent_id: str,
    round_no: int,
    warnings: list[str],
) -> WorkAction:
    if work.type in {"publish", "verify"} and isinstance(work.payload, dict):
        payload = deepcopy(work.payload)
        artifact_id = str(payload.get("id", ""))
        if artifact_id and artifact_id in env.artifacts:
            replacement = f"{artifact_id}-{agent_id}-r{round_no}"
            counter = 2
            while replacement in env.artifacts:
                replacement = f"{artifact_id}-{agent_id}-r{round_no}-{counter}"
                counter += 1
            payload["id"] = replacement
            warnings.append(f"renamed_duplicate_artifact:{artifact_id}->{replacement}")
        if work.type == "verify" and work.target not in env.artifacts:
            warnings.append(f"verify_unknown_target_to_inspect:{work.target}")
            return WorkAction("inspect", target=work.target)
        return replace(work, payload=payload)
    if work.type == "edit_final":
        try:
            operations = list(work.payload["operations"])
            apply_json_patch(env.official_game, operations)
        except (KeyError, TypeError, ValueError) as error:
            warnings.append(f"invalid_patch_to_inspect:{error}")
            return WorkAction("inspect", target="official_game")
    return work


def _guard_message(
    env: CollaborationEnvironment,
    message: MessageAction,
    agent_id: str,
    warnings: list[str],
) -> MessageAction:
    if message.type == "broadcast":
        if message.target_agent is not None:
            warnings.append("broadcast_target_cleared")
        return replace(message, target_agent=None)
    if message.type == "none":
        return message
    if message.target_agent not in env.agent_ids or message.target_agent == agent_id:
        warnings.append(f"invalid_message_target_noop:{message.target_agent}")
        return MessageAction()
    return message

