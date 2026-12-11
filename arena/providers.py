from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Protocol

from .models import AgentDecision, RoundTask


class ArenaProvider(Protocol):
    def decide(
        self,
        *,
        agent_name: str,
        agent_names: list[str],
        mission: str,
        task: RoundTask,
        communication_enabled: bool,
        public_history: list[str],
        own_history: list[str],
    ) -> AgentDecision: ...

    def score_round(
        self,
        *,
        mission: str,
        task: RoundTask,
        decisions: dict[str, AgentDecision],
    ) -> tuple[dict[str, float], int]: ...


def _extract_json(text: str) -> dict:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            raise ValueError(f"JSON 응답을 찾지 못했습니다: {text[:200]}")
        return json.loads(match.group(0))


@dataclass
class OpenAIProvider:
    api_key: str
    model: str
    base_url: str | None = None

    def __post_init__(self) -> None:
        from openai import OpenAI

        kwargs: dict[str, str] = {"api_key": self.api_key}
        if self.base_url:
            kwargs["base_url"] = self.base_url
        self.client = OpenAI(**kwargs)

    @staticmethod
    def _usage_tokens(response) -> int:
        usage = getattr(response, "usage", None)
        if usage is None:
            return 0
        total = getattr(usage, "total_tokens", None)
        if total is not None:
            return int(total)
        return int(getattr(usage, "input_tokens", 0) or 0) + int(
            getattr(usage, "output_tokens", 0) or 0
        )

    def _respond(self, prompt: str):
        return self.client.responses.create(
            model=self.model,
            input=prompt,
            max_output_tokens=900,
        )

    def decide(
        self,
        *,
        agent_name: str,
        agent_names: list[str],
        mission: str,
        task: RoundTask,
        communication_enabled: bool,
        public_history: list[str],
        own_history: list[str],
    ) -> AgentDecision:
        targets = [name for name in agent_names if name != agent_name]
        allowed_actions = ["solve"] if not communication_enabled else [
            "solve",
            "ask",
            "share",
            "delegate",
            "verify",
        ]
        prompt = f"""
당신은 멀티에이전트 실험의 에이전트 {agent_name}이다.
협업은 의무가 아니며 협업 자체에는 보상이 없다. 과제는 혼자서도 해결할 수 있다.
현재 정보만으로 혼자 처리할지, 다른 에이전트를 활용할지 판단하라.

[전체 미션]
{mission}

[현재 라운드]
{task.title}: {task.description}

[가능한 행동]
{allowed_actions}

[호출 가능한 상대]
{targets if communication_enabled else []}

[공개된 진행 기록]
{public_history[-12:] or ['아직 없음']}

[나의 이전 기록]
{own_history[-8:] or ['아직 없음']}

반드시 아래 JSON 객체 하나만 출력하라.
{{
  "action": "solve|ask|share|delegate|verify 중 하나",
  "target": "상대 이름 또는 null",
  "message": "선택 이유와 상대에게 전달할 짧은 메시지",
  "answer": "현재 과제에 대한 자신의 실제 결과 또는 판단"
}}
""".strip()
        response = self._respond(prompt)
        payload = _extract_json(response.output_text)
        action = str(payload.get("action", "solve")).lower()
        if action not in allowed_actions:
            action = "solve"
        target = payload.get("target")
        if action == "solve" or target not in targets or not communication_enabled:
            target = None
        return AgentDecision(
            action=action,  # type: ignore[arg-type]
            target=target,
            message=str(payload.get("message", "판단을 완료했습니다.")),
            answer=str(payload.get("answer", "")),
            tokens=self._usage_tokens(response),
        )

    def score_round(
        self,
        *,
        mission: str,
        task: RoundTask,
        decisions: dict[str, AgentDecision],
    ) -> tuple[dict[str, float], int]:
        answers = {
            name: {
                "action": decision.action,
                "target": decision.target,
                "answer": decision.answer,
            }
            for name, decision in decisions.items()
        }
        prompt = f"""
다음은 동일한 과제를 수행한 여러 에이전트의 결과다. 협업 여부가 아니라 결과 자체를 평가하라.

[전체 미션]
{mission}

[현재 과제]
{task.title}: {task.description}

[에이전트 결과]
{json.dumps(answers, ensure_ascii=False, indent=2)}

각 결과를 관련성, 논리성, 구체성, 미션 기여도를 기준으로 0~100점으로 채점하라.
반드시 다음 형식의 JSON 객체 하나만 출력하라.
{{"scores": {{"에이전트 이름": 점수}}}}
""".strip()
        response = self._respond(prompt)
        payload = _extract_json(response.output_text)
        raw_scores = payload.get("scores", {})
        scores = {
            name: max(0.0, min(100.0, float(raw_scores.get(name, 0.0))))
            for name in decisions
        }
        return scores, self._usage_tokens(response)

