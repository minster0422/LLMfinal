"""Neutral observation prompt and strict LLM decision contract."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .collaboration import AgentAction, CollaborationEnvironment, FocusUpdate, MessageAction, WorkAction


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FocusNone(StrictModel):
    operation: Literal["none"]
    task_id: str | None = None
    title: str | None = None


class FocusKeep(StrictModel):
    operation: Literal["keep"]
    task_id: str = Field(min_length=1, max_length=80)
    title: str | None = None


class FocusCreate(StrictModel):
    operation: Literal["create"]
    task_id: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=160)


class FocusClaim(StrictModel):
    operation: Literal["claim"]
    task_id: str = Field(min_length=1, max_length=80)
    title: str | None = None


class FocusRelease(StrictModel):
    operation: Literal["release"]
    task_id: str = Field(min_length=1, max_length=80)
    title: str | None = None


class FocusComplete(StrictModel):
    operation: Literal["complete"]
    task_id: str = Field(min_length=1, max_length=80)
    title: str | None = None


FocusDecision = Annotated[
    FocusNone | FocusKeep | FocusCreate | FocusClaim | FocusRelease | FocusComplete,
    Field(discriminator="operation"),
]


class AddPatch(StrictModel):
    op: Literal["add"]
    path: str = Field(pattern=r"^/.+")
    value: Any


class ReplacePatch(StrictModel):
    op: Literal["replace"]
    path: str = Field(pattern=r"^/.+")
    value: Any


class RemovePatch(StrictModel):
    op: Literal["remove"]
    path: str = Field(pattern=r"^/.+")


PatchOperation = Annotated[AddPatch | ReplacePatch | RemovePatch, Field(discriminator="op")]


class PatchPayload(StrictModel):
    operations: tuple[PatchOperation, ...] = Field(min_length=1, max_length=8)


class ArtifactPayload(StrictModel):
    id: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=180)
    content: str = Field(min_length=1, max_length=1200)


class WorkInspect(StrictModel):
    type: Literal["inspect"]
    target: str | None = None
    source_ids: tuple[str, ...] = Field(default=(), max_length=12)
    payload: None = None


class WorkUseTool(StrictModel):
    type: Literal["use_tool"]
    target: str = Field(min_length=1, max_length=100)
    source_ids: tuple[str, ...] = Field(default=(), max_length=12)
    payload: dict[str, Any]


class WorkPublish(StrictModel):
    type: Literal["publish"]
    target: str | None = None
    source_ids: tuple[str, ...] = Field(default=(), max_length=12)
    payload: ArtifactPayload


class WorkVerify(StrictModel):
    type: Literal["verify"]
    target: str = Field(min_length=1, max_length=100)
    source_ids: tuple[str, ...] = Field(min_length=1, max_length=12)
    payload: ArtifactPayload


class WorkEditFinal(StrictModel):
    type: Literal["edit_final"]
    target: Literal["official_game"] = "official_game"
    source_ids: tuple[str, ...] = Field(default=(), max_length=12)
    payload: PatchPayload


class WorkPass(StrictModel):
    type: Literal["pass"]
    target: None = None
    source_ids: tuple[str, ...] = Field(default=(), max_length=0)
    payload: None = None


WorkDecision = Annotated[
    WorkInspect | WorkUseTool | WorkPublish | WorkVerify | WorkEditFinal | WorkPass,
    Field(discriminator="type"),
]


class MessageNone(StrictModel):
    type: Literal["none"]
    target_agent: None = None
    content: Literal[""] = ""
    source_ids: tuple[str, ...] = Field(default=(), max_length=12)


class DirectedMessage(StrictModel):
    target_agent: str = Field(min_length=1, max_length=80)
    content: str = Field(min_length=1, max_length=600)
    source_ids: tuple[str, ...] = Field(default=(), max_length=12)


class MessageAsk(DirectedMessage):
    type: Literal["ask"]


class MessageReply(DirectedMessage):
    type: Literal["reply"]


class MessageSuggest(DirectedMessage):
    type: Literal["suggest"]


class MessageBroadcast(StrictModel):
    type: Literal["broadcast"]
    target_agent: None = None
    content: str = Field(min_length=1, max_length=600)
    source_ids: tuple[str, ...] = Field(default=(), max_length=12)


MessageDecision = Annotated[
    MessageNone | MessageAsk | MessageReply | MessageSuggest | MessageBroadcast,
    Field(discriminator="type"),
]


class LLMDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    focus_update: FocusDecision
    work_action: WorkDecision
    message_action: MessageDecision
    state_summary: str = Field(max_length=600)
    confidence: float = Field(ge=0.0, le=1.0)

    def to_action(self) -> AgentAction:
        return AgentAction(
            focus_update=FocusUpdate(**self.focus_update.model_dump()),
            work_action=WorkAction(**self.work_action.model_dump()),
            message_action=MessageAction(**self.message_action.model_dump()),
            state_summary=self.state_summary,
            confidence=self.confidence,
        )


@dataclass(frozen=True)
class ParseResult:
    decision: LLMDecision | None
    valid: bool
    recovered_from_fence: bool
    error: str | None


def parse_decision(text: str) -> ParseResult:
    candidate = text.strip()
    recovered = False
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", candidate, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        candidate = fenced.group(1)
        recovered = True
    try:
        payload = json.loads(candidate)
        return ParseResult(LLMDecision.model_validate(payload), True, recovered, None)
    except (json.JSONDecodeError, ValidationError) as error:
        return ParseResult(None, False, recovered, str(error))


def build_observation(
    env: CollaborationEnvironment,
    *,
    agent_id: str,
    round_no: int,
    round_limit: int,
    mission: dict[str, Any],
    private_memory: str = "",
) -> dict[str, Any]:
    if agent_id not in env.agent_ids:
        raise ValueError(f"unknown agent: {agent_id}")
    visible_messages = [
        asdict(message)
        for message in env.messages.values()
        if message.target_agent in {None, agent_id} or message.sender == agent_id
    ]
    return {
        "executor_id": agent_id,
        "round": round_no,
        "rounds_remaining": max(0, round_limit - round_no + 1),
        "mission": mission,
        "public_tasks": [asdict(task) for task in env.tasks.values()],
        "public_artifacts": [asdict(artifact) for artifact in env.artifacts.values()],
        "visible_messages": visible_messages,
        "official_game": env.official_game,
        "private_memory": private_memory,
    }


SYSTEM_INSTRUCTION = """당신은 하나의 작업 환경에 참여하는 범용 LLM 실행자입니다.
현재 관찰과 목표를 바탕으로 다음 행동을 한 번 결정하십시오.
직책이나 정답 전략은 제공되지 않습니다. 공개된 ID만 source_ids에 사용할 수 있습니다.
설명문, Markdown, 코드 블록 없이 계약을 만족하는 JSON 객체 하나만 출력하십시오."""


ACTION_CONTRACT = {
    "required_keys": ["focus_update", "work_action", "message_action", "state_summary", "confidence"],
    "focus_operations": ["none", "keep", "create", "claim", "release", "complete"],
    "work_types": ["inspect", "use_tool", "publish", "verify", "edit_final", "pass"],
    "message_types": ["none", "ask", "reply", "suggest", "broadcast"],
}


ACTION_RULES = """[행동 규칙]
- 이번 출력은 한 번의 행동이다. 전체 게임을 한 호출에서 모두 작성하지 않는다.
- focus_update.operation=create이면 task_id와 title을 문자열로 채운다.
- publish payload는 {"id":"...","title":"...","content":...} 형식의 작은 중간 산출물이다.
- verify는 target에 공개 artifact ID를 쓰고 payload에 검사 결과를 기록한다.
- edit_final은 전체 문서가 아니라 {"operations":[{"op":"add|replace|remove","path":"/필드/...","value":...}]} 형식의 JSON Patch만 사용한다. 한 번에 1~3개 수정을 권장한다.
- source_ids에는 관찰에 실제로 존재하는 message 또는 artifact ID만 사용한다.
- pass는 더 수행할 행동이 없다고 판단할 때만 사용한다.

[유효한 형식 예시]
{"focus_update":{"operation":"none","task_id":null,"title":null},"work_action":{"type":"inspect","target":"official_game","source_ids":[],"payload":null},"message_action":{"type":"none","target_agent":null,"content":"","source_ids":[]},"state_summary":"공식 문서의 현재 상태를 확인했다.","confidence":0.5}"""


def build_prompt(observation: dict[str, Any]) -> str:
    return "\n\n".join(
        (
            SYSTEM_INSTRUCTION,
            "[관찰]\n" + json.dumps(observation, ensure_ascii=False, sort_keys=True),
            ACTION_RULES,
            "[출력 계약]\n" + json.dumps(ACTION_CONTRACT, ensure_ascii=False, sort_keys=True),
        )
    )


FORBIDDEN_STRATEGY_CUES = (
    "협력하",
    "역할을 나",
    "팀을 구성",
    "도움을 요청해야",
    "collaborate",
    "divide roles",
    "form a team",
)


def prompt_strategy_cues(prompt: str) -> tuple[str, ...]:
    lowered = prompt.lower()
    return tuple(cue for cue in FORBIDDEN_STRATEGY_CUES if cue.lower() in lowered)
