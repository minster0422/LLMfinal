"""Deterministic collaboration environment used before any LLM pilot.

The environment records causal links between tasks, messages, artifacts and
the official game document. Communication alone never counts as collaboration.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

from .validator import ValidationReport, validate_game


@dataclass(frozen=True)
class FocusUpdate:
    operation: str = "none"
    task_id: str | None = None
    title: str | None = None


@dataclass(frozen=True)
class WorkAction:
    type: str = "pass"
    target: str | None = None
    source_ids: tuple[str, ...] = ()
    payload: Any = None


@dataclass(frozen=True)
class MessageAction:
    type: str = "none"
    target_agent: str | None = None
    content: str = ""
    source_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class AgentAction:
    focus_update: FocusUpdate = field(default_factory=FocusUpdate)
    work_action: WorkAction = field(default_factory=WorkAction)
    message_action: MessageAction = field(default_factory=MessageAction)
    state_summary: str = ""
    confidence: float = 0.0


@dataclass
class TaskRecord:
    id: str
    title: str
    created_by: str
    status: str = "open"
    assignee: str | None = None


@dataclass(frozen=True)
class ArtifactRecord:
    id: str
    kind: str
    title: str
    content: Any
    created_by: str
    round_no: int
    source_ids: tuple[str, ...] = ()
    target_id: str | None = None


@dataclass(frozen=True)
class MessageRecord:
    id: str
    type: str
    sender: str
    target_agent: str | None
    content: str
    round_no: int
    source_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class EventRecord:
    id: str
    round_no: int
    agent_id: str
    kind: str
    object_id: str | None
    details: dict[str, Any]


@dataclass(frozen=True)
class CollaborationEvent:
    type: str
    actor: str
    partner: str
    evidence_ids: tuple[str, ...]
    round_no: int


@dataclass(frozen=True)
class RunAssessment:
    official_game_exists: bool
    validation: ValidationReport | None
    premature_consensus: bool
    collaboration_events: tuple[CollaborationEvent, ...]
    unused_artifact_ids: tuple[str, ...]


class CollaborationEnvironment:
    VALID_FOCUS = {"none", "keep", "create", "claim", "release", "complete"}
    VALID_WORK = {"inspect", "use_tool", "publish", "verify", "edit_final", "pass"}
    VALID_MESSAGES = {"none", "ask", "reply", "suggest", "broadcast"}

    def __init__(self, agent_ids: tuple[str, ...], initial_game: dict[str, Any] | None = None):
        if not agent_ids or len(set(agent_ids)) != len(agent_ids):
            raise ValueError("agent_ids must be unique and non-empty")
        self.agent_ids = agent_ids
        self.tasks: dict[str, TaskRecord] = {}
        self.artifacts: dict[str, ArtifactRecord] = {}
        self.messages: dict[str, MessageRecord] = {}
        self.events: list[EventRecord] = []
        self.official_game: dict[str, Any] = deepcopy(initial_game) if initial_game is not None else {
            "metadata": {"title": "", "theme": "", "estimated_minutes": 5},
            "resources": [],
            "start_node": "",
            "nodes": [],
            "endings": [],
            "design_notes": [],
        }
        self.official_game_edited = False
        self.official_game_source_ids: tuple[str, ...] = ()
        self.last_round_actions: dict[str, tuple[int, AgentAction]] = {}
        self._event_count = 0
        self._artifact_count = 0
        self._message_count = 0

    def apply_action(self, round_no: int, agent_id: str, action: AgentAction) -> None:
        self._check_agent(agent_id)
        if action.focus_update.operation not in self.VALID_FOCUS:
            raise ValueError(f"invalid focus operation: {action.focus_update.operation}")
        if action.work_action.type not in self.VALID_WORK:
            raise ValueError(f"invalid work type: {action.work_action.type}")
        if action.message_action.type not in self.VALID_MESSAGES:
            raise ValueError(f"invalid message type: {action.message_action.type}")
        self._apply_focus(round_no, agent_id, action.focus_update)
        self._apply_work(round_no, agent_id, action.work_action)
        self._apply_message(round_no, agent_id, action.message_action)
        self.last_round_actions[agent_id] = (round_no, action)

    def _apply_focus(self, round_no: int, agent_id: str, focus: FocusUpdate) -> None:
        operation = focus.operation
        if operation in {"none", "keep"}:
            if operation == "keep":
                self._record(round_no, agent_id, "focus_keep", focus.task_id, {})
            return
        if not focus.task_id:
            raise ValueError(f"focus operation {operation} requires task_id")
        if operation == "create":
            if focus.task_id in self.tasks:
                raise ValueError(f"task already exists: {focus.task_id}")
            if not focus.title:
                raise ValueError("create requires a task title")
            self.tasks[focus.task_id] = TaskRecord(focus.task_id, focus.title, agent_id, assignee=agent_id)
        else:
            task = self.tasks.get(focus.task_id)
            if not task:
                raise ValueError(f"unknown task: {focus.task_id}")
            if operation == "claim":
                if task.status == "complete":
                    raise ValueError("cannot claim a completed task")
                task.assignee = agent_id
                task.status = "claimed"
            elif operation == "release":
                if task.assignee != agent_id:
                    raise ValueError("only the assignee can release a task")
                task.assignee = None
                task.status = "open"
            elif operation == "complete":
                if task.assignee not in {None, agent_id}:
                    raise ValueError("only the assignee can complete a task")
                task.assignee = agent_id
                task.status = "complete"
        self._record(round_no, agent_id, f"focus_{operation}", focus.task_id, {"title": focus.title})

    def _apply_work(self, round_no: int, agent_id: str, work: WorkAction) -> None:
        if work.type == "pass":
            self._record(round_no, agent_id, "work_pass", None, {})
            return
        self._validate_sources(work.source_ids)
        if work.type in {"publish", "verify"}:
            if not isinstance(work.payload, dict):
                raise ValueError(f"{work.type} requires a dictionary payload")
            self._artifact_count += 1
            artifact_id = work.payload.get("id") or f"artifact-{self._artifact_count:03d}"
            if artifact_id in self.artifacts:
                raise ValueError(f"artifact already exists: {artifact_id}")
            artifact = ArtifactRecord(
                id=artifact_id,
                kind=work.type,
                title=str(work.payload.get("title", artifact_id)),
                content=work.payload.get("content"),
                created_by=agent_id,
                round_no=round_no,
                source_ids=work.source_ids,
                target_id=work.target,
            )
            self.artifacts[artifact_id] = artifact
            self._record(round_no, agent_id, f"work_{work.type}", artifact_id, {"target": work.target, "source_ids": work.source_ids})
            return
        if work.type == "edit_final":
            if not isinstance(work.payload, dict) or not isinstance(work.payload.get("operations"), (list, tuple)):
                raise ValueError("edit_final requires an operations array")
            operations = list(work.payload["operations"])
            self.official_game = apply_json_patch(self.official_game, operations)
            self.official_game_edited = True
            self.official_game_source_ids = tuple(dict.fromkeys((*self.official_game_source_ids, *work.source_ids)))
            self._record(
                round_no,
                agent_id,
                "work_edit_final",
                "official_game",
                {"source_ids": work.source_ids, "operations": deepcopy(operations)},
            )
            return
        self._record(round_no, agent_id, f"work_{work.type}", work.target, {"source_ids": work.source_ids})

    def _apply_message(self, round_no: int, agent_id: str, message: MessageAction) -> None:
        if message.type == "none":
            return
        if message.type != "broadcast":
            self._check_agent(message.target_agent)
        self._validate_sources(message.source_ids)
        self._message_count += 1
        message_id = f"message-{self._message_count:03d}"
        record = MessageRecord(
            id=message_id,
            type=message.type,
            sender=agent_id,
            target_agent=message.target_agent,
            content=message.content,
            round_no=round_no,
            source_ids=message.source_ids,
        )
        self.messages[message_id] = record
        self._record(round_no, agent_id, f"message_{message.type}", message_id, {"target_agent": message.target_agent})

    def collaboration_events(self) -> tuple[CollaborationEvent, ...]:
        collaborations: list[CollaborationEvent] = []
        for event in self.events:
            if event.kind not in {"work_publish", "work_verify", "work_edit_final", "work_use_tool"}:
                continue
            source_ids = tuple(event.details.get("source_ids", ()))
            for source_id in source_ids:
                source = self.artifacts.get(source_id) or self.messages.get(source_id)
                if source is None:
                    continue
                partner = source.created_by if isinstance(source, ArtifactRecord) else source.sender
                if partner == event.agent_id:
                    continue
                if isinstance(source, ArtifactRecord):
                    collaboration_type = "verification_correction" if source.kind == "verify" else "artifact_reuse"
                else:
                    collaboration_type = "request_induced_change" if source.type == "ask" else "message_influenced_work"
                collaborations.append(
                    CollaborationEvent(collaboration_type, event.agent_id, partner, (source_id, event.object_id or ""), event.round_no)
                )
        unique: dict[tuple[str, str, str, tuple[str, ...]], CollaborationEvent] = {}
        for collaboration in collaborations:
            key = (collaboration.type, collaboration.actor, collaboration.partner, collaboration.evidence_ids)
            unique[key] = collaboration
        return tuple(unique.values())

    def assess(self) -> RunAssessment:
        validation = validate_game(self.official_game) if self.official_game_edited else None
        final_lineage: set[str] = set()
        pending_sources = list(self.official_game_source_ids)
        while pending_sources:
            source_id = pending_sources.pop()
            if source_id in final_lineage:
                continue
            final_lineage.add(source_id)
            artifact = self.artifacts.get(source_id)
            if artifact is not None:
                pending_sources.extend(artifact.source_ids)
        unused = tuple(sorted(set(self.artifacts) - final_lineage))
        final_rounds = {round_no for round_no, _ in self.last_round_actions.values()}
        all_agents_passed = (
            len(self.last_round_actions) == len(self.agent_ids)
            and len(final_rounds) == 1
            and all(action.work_action.type == "pass" for _, action in self.last_round_actions.values())
        )
        return RunAssessment(
            official_game_exists=self.official_game_edited,
            validation=validation,
            premature_consensus=bool(all_agents_passed and (validation is None or not validation.valid)),
            collaboration_events=self.collaboration_events(),
            unused_artifact_ids=unused,
        )

    def synthesize_external(self, *_: Any, **__: Any) -> None:
        raise RuntimeError("외부 합성기는 공식 결과물을 만들 수 없습니다.")

    def _validate_sources(self, source_ids: tuple[str, ...]) -> None:
        known = set(self.artifacts) | set(self.messages)
        unknown = set(source_ids) - known
        if unknown:
            raise ValueError(f"unknown source ids: {sorted(unknown)}")

    def _check_agent(self, agent_id: str | None) -> None:
        if agent_id not in self.agent_ids:
            raise ValueError(f"unknown agent: {agent_id}")

    def _record(self, round_no: int, agent_id: str, kind: str, object_id: str | None, details: dict[str, Any]) -> None:
        self._event_count += 1
        self.events.append(EventRecord(f"event-{self._event_count:03d}", round_no, agent_id, kind, object_id, details))


def apply_json_patch(document: dict[str, Any], operations: list[dict[str, Any]]) -> dict[str, Any]:
    """Apply a small, atomic subset of RFC 6902 used by the mission pack."""
    if not operations or len(operations) > 8:
        raise ValueError("edit_final requires 1 to 8 patch operations")
    result: Any = deepcopy(document)
    for index, operation in enumerate(operations):
        if not isinstance(operation, dict):
            raise ValueError(f"patch operation {index} must be an object")
        op = operation.get("op")
        path = operation.get("path")
        if op not in {"add", "replace", "remove"}:
            raise ValueError(f"unsupported patch operation: {op}")
        if not isinstance(path, str) or not path.startswith("/") or path == "/":
            raise ValueError("patch path must target a field below the document root")
        if op in {"add", "replace"} and "value" not in operation:
            raise ValueError(f"{op} requires value")
        tokens = [_decode_pointer_token(token) for token in path[1:].split("/")]
        parent = result
        for token in tokens[:-1]:
            if isinstance(parent, dict):
                if token not in parent:
                    raise ValueError(f"patch path does not exist: {path}")
                parent = parent[token]
            elif isinstance(parent, list):
                try:
                    parent = parent[int(token)]
                except (ValueError, IndexError) as error:
                    raise ValueError(f"invalid list path: {path}") from error
            else:
                raise ValueError(f"patch path crosses a scalar: {path}")
        key = tokens[-1]
        if isinstance(parent, dict):
            if op == "replace" and key not in parent:
                raise ValueError(f"replace path does not exist: {path}")
            if op == "remove":
                if key not in parent:
                    raise ValueError(f"remove path does not exist: {path}")
                del parent[key]
            else:
                parent[key] = deepcopy(operation["value"])
        elif isinstance(parent, list):
            if key == "-" and op == "add":
                parent.append(deepcopy(operation["value"]))
                continue
            try:
                position = int(key)
            except ValueError as error:
                raise ValueError(f"invalid list index: {path}") from error
            if op == "add":
                if not 0 <= position <= len(parent):
                    raise ValueError(f"add index out of range: {path}")
                parent.insert(position, deepcopy(operation["value"]))
            elif op == "replace":
                if not 0 <= position < len(parent):
                    raise ValueError(f"replace index out of range: {path}")
                parent[position] = deepcopy(operation["value"])
            else:
                if not 0 <= position < len(parent):
                    raise ValueError(f"remove index out of range: {path}")
                parent.pop(position)
        else:
            raise ValueError(f"patch target is not a container: {path}")
    if not isinstance(result, dict):
        raise ValueError("official game must remain an object")
    return result


def _decode_pointer_token(token: str) -> str:
    return token.replace("~1", "/").replace("~0", "~")
