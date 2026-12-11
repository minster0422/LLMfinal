from __future__ import annotations

from dataclasses import dataclass
import json
from types import SimpleNamespace
from typing import Literal

from .pilot_models import (
    Artifact,
    JudgeResult,
    OrganizationMode,
    PilotAction,
    PilotDecision,
    PilotEvent,
    PilotScenario,
    Ticket,
)
from .providers import _extract_json


def _clip(text: str, limit: int = 700) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _artifact_payload(artifacts: list[Artifact], limit: int = 6) -> list[dict[str, object]]:
    return [
        {
            "id": artifact.id,
            "owner": artifact.owner,
            "title": artifact.title,
            "content": _clip(artifact.content, 650),
            "shared": artifact.shared,
            "known_facts": [_clip(value, 180) for value in artifact.known_facts[:4]],
            "missing_inputs": [_clip(value, 180) for value in artifact.missing_inputs[:4]],
            "assumptions": [_clip(value, 180) for value in artifact.assumptions[:4]],
            "confidence": artifact.confidence,
        }
        for artifact in artifacts[-limit:]
    ]


@dataclass
class PilotOpenAIProvider:
    api_key: str
    model: str
    base_url: str | None = None
    judge_model: str | None = None
    api_style: Literal["responses", "chat"] = "responses"
    max_output_tokens: int = 1100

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

    def _respond(
        self,
        prompt: str,
        max_output_tokens: int | None = None,
        model: str | None = None,
    ):
        selected_model = model or self.model
        token_limit = max_output_tokens or self.max_output_tokens
        if self.api_style == "chat":
            response = self.client.chat.completions.create(
                model=selected_model,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=token_limit,
            )
            content = response.choices[0].message.content or ""
            return SimpleNamespace(output_text=content, usage=response.usage)
        return self.client.responses.create(
            model=selected_model,
            input=prompt,
            max_output_tokens=token_limit,
        )

    def decide(
        self,
        *,
        agent_name: str,
        agent_names: list[str],
        task_board: dict[str, str],
        ticket: Ticket,
        assigned_ticket_id: str | None,
        remaining_budget: int,
        generation_seed: int,
        scenario: PilotScenario,
        mode: OrganizationMode,
        round_no: int,
        allowed_actions: list[PilotAction],
        allowed_targets: list[str],
        shared_artifacts: list[Artifact],
        visible_events: list[PilotEvent],
        own_artifacts: list[Artifact],
        fixed_role: str | None,
    ) -> PilotDecision:
        self._generation_seed = generation_seed
        recent_events = [
            {
                "round": event.round_no,
                "actor": event.actor,
                "action": event.action,
                "target": event.target,
                "message": _clip(event.message, 360),
                "artifact_id": event.artifact_id,
            }
            for event in visible_events[-8:]
        ]
        ticket_by_id = {item.id: item for item in scenario.tickets}
        task_board_details = [
            {
                "id": item.id,
                "title": item.title,
                "objective": item.objective,
                "owner": task_board.get(item.id, "미배정"),
                "public_results": sum(
                    artifact.ticket_id == item.id and artifact.shared
                    for artifact in shared_artifacts
                ),
            }
            for item in scenario.tickets
        ]
        assigned_ticket = ticket_by_id.get(assigned_ticket_id or "")
        assigned_task = (
            {
                "id": assigned_ticket.id,
                "title": assigned_ticket.title,
                "objective": assigned_ticket.objective,
            }
            if assigned_ticket
            else None
        )
        pending_requests = []
        for request in visible_events:
            if request.action != "ask" or request.target != agent_name:
                continue
            answered = any(
                response.action == "respond"
                and response.actor == agent_name
                and response.target == request.actor
                and (response.round_no, response.turn_no) > (request.round_no, request.turn_no)
                for response in visible_events
            )
            if not answered:
                pending_requests.append(
                    {
                        "from": request.actor,
                        "round": request.round_no,
                        "message": request.message,
                        "ticket_id": request.ticket_id,
                    }
                )
        mode_instruction = {
            "isolated": "다른 에이전트의 존재나 결과를 사용할 수 없다. 자신의 티켓만 독립적으로 해결한다.",
            "fixed": f"조직도와 보고 경로가 고정되어 있다. 지정 역할: {fixed_role}",
            "free": (
                "역할과 보고 경로가 정해져 있지 않다. 협업은 의무가 아니며 대화 자체에는 보상이 없다. "
                "결과의 정확도나 중복 작업 감소에 실질적으로 도움이 될 때만 상대를 선택한다."
            ),
        }[mode]
        prompt = f"""
당신은 동일한 범용 LLM을 사용하는 에이전트 {agent_name}이다. 현재 라운드는 {round_no}다.

[공동 미션]
{scenario.mission}

[현재 조직 조건]
{mode_instruction}

[공개 작업 현황판]
{json.dumps(task_board_details, ensure_ascii=False, indent=2)}

[당신만 처음 받은 자료]
자료 이름: {ticket.title}
자료 내용: {ticket.source_text}

[현재 맡은 작업]
{json.dumps(assigned_task, ensure_ascii=False, indent=2) if assigned_task else '아직 없음'}

[나에게 온 미응답 도움 요청]
{json.dumps(pending_requests, ensure_ascii=False, indent=2)}

[남은 팀 토큰 예산]
{remaining_budget}

[이번에 가능한 행동]
{allowed_actions}

[선택 가능한 상대]
{allowed_targets}

[공유 작업 공간의 산출물]
{json.dumps(_artifact_payload(shared_artifacts), ensure_ascii=False, indent=2)}

[나의 기존 산출물]
{json.dumps(_artifact_payload(own_artifacts, limit=3), ensure_ascii=False, indent=2)}

[관찰 가능한 최근 행동]
{json.dumps(recent_events, ensure_ascii=False, indent=2)}

먼저 맡은 목표와 현재 근거를 비교하여 알고 있는 사실, 부족한 입력, 불가피한 가정을 구분하라.
그 다음 실제 업무를 수행하면서 조정 행동 하나를 함께 선택하라. 행동은 업무를 대신하지 않는다.
- claim이나 ask를 선택해도 이번 턴에 가능한 분석·계산은 artifact_content에 남긴다.
- 자료에 없는 수치나 사실을 임의로 만들지 않는다. 없으면 missing_inputs에 기록한다.
- 같은 내용을 반복하지 말고 새 계산, 새 근거, 검증 또는 통합 중 하나를 추가한다.
- none은 소통하지 않고 자신의 작업만 계속한다는 뜻이다. work와 같은 업무 결과는 어떤 행동에서도 artifact_content에 쓴다.
- claim은 미배정 작업을 스스로 맡을 때 사용하고 ticket_id에 작업 ID를 쓴다.
- claim할 때는 작업 ID 순서가 아니라 자신의 초기 자료로 실제 기여할 수 있는 목표를 고른다.
- 아직 맡은 작업이 없고 초기 자료와 맞는 미배정 작업이 있다면 반복 질문보다 claim을 우선 검토한다.
- release는 현재 작업을 작업판에 돌려놓을 때 사용한다.
- delegate는 현재 작업을 다른 에이전트에게 넘길 때 사용한다.
- ask는 구체적으로 부족한 정보가 있고 적절한 상대가 있을 때만 사용한다.
- 나에게 온 미응답 도움 요청이 있고 답할 근거가 있다면 respond를 우선 검토한다. 협업은 의무가 아니므로 도움이 안 되면 거절할 수 있다.
- share/respond/verify/integrate에서 다른 산출물을 사용했다면 실제 ID를 used_artifact_ids에 기록한다.
- 최종 라운드에는 공유된 근거를 실제로 사용한 통합안 또는 제출안을 우선 검토한다.
- submit의 artifact_content에는 제출한다는 말이 아니라 현재 근거로 작성한 완결된 최종안을 쓴다.
- artifact_content에는 인사말이 아니라 계산·근거·판단 등 재사용 가능한 실제 결과를 작성한다.
- 내부 사고 과정은 쓰지 말고 외부에 공개 가능한 짧은 선택 이유만 public_reason에 쓴다.
- stance는 20자, public_reason과 message는 각각 80자 이내로 쓴다.
- release만 artifact_title과 artifact_content를 빈 문자열로 쓴다.

반드시 JSON 객체 하나만 출력하라.
{{
  "action": "{ '|'.join(allowed_actions) } 중 하나",
  "target": "선택 가능한 상대 또는 null",
  "ticket_id": "claim할 작업 ID, 아니면 현재 작업 ID 또는 null",
  "stance": "현재 권고 입장을 20자 이내로 요약",
  "public_reason": "이 행동을 선택한 공개 가능한 이유",
  "message": "상대 또는 공유 공간에 남길 짧은 메시지",
  "artifact_title": "산출물 제목",
  "artifact_content": "이번 행동에서 만든 실제 업무 결과",
  "known_facts": ["자료나 공유 산출물로 확인한 핵심 사실"],
  "missing_inputs": ["현재 목표 완성에 필요한데 아직 없는 정보"],
  "assumptions": ["근거가 부족해 명시적으로 둔 가정. 없으면 빈 배열"],
  "used_artifact_ids": ["실제로 사용한 산출물 ID"],
  "confidence": 0.0
}}
""".strip()
        response = self._respond(prompt)
        format_valid = True
        try:
            payload = _extract_json(response.output_text)
        except (ValueError, json.JSONDecodeError):
            format_valid = False
            payload = {
                "action": allowed_actions[0],
                "target": None,
                "ticket_id": assigned_ticket_id,
                "stance": "판단 보류",
                "public_reason": "모델 응답의 JSON 형식이 올바르지 않아 기본 행동으로 처리했습니다.",
                "message": "",
                "artifact_title": f"{agent_name} 형식 오류 복구 결과",
                "artifact_content": response.output_text,
                "used_artifact_ids": [],
                "confidence": 0.0,
            }
        action = str(payload.get("action", allowed_actions[0])).lower()
        if action not in allowed_actions:
            action = allowed_actions[0]
        target = payload.get("target")
        if target not in allowed_targets:
            target = None
        selected_ticket_id = payload.get("ticket_id")
        if selected_ticket_id not in task_board:
            selected_ticket_id = assigned_ticket_id
        raw_ids = payload.get("used_artifact_ids", [])
        if not isinstance(raw_ids, list):
            raw_ids = []
        def _string_list(key: str) -> tuple[str, ...]:
            value = payload.get(key, [])
            if not isinstance(value, list):
                return ()
            return tuple(str(item) for item in value if str(item).strip())
        try:
            confidence = max(0.0, min(1.0, float(payload.get("confidence", 0.5))))
        except (TypeError, ValueError):
            confidence = 0.5
        return PilotDecision(
            action=action,  # type: ignore[arg-type]
            target=target,
            ticket_id=selected_ticket_id,
            stance=str(payload.get("stance", "판단 보류"))[:40],
            public_reason=str(payload.get("public_reason", "현재 업무에 필요한 행동을 선택했습니다.")),
            message=str(payload.get("message", "")),
            artifact_title=str(payload.get("artifact_title", "중간 결과")),
            artifact_content=str(payload.get("artifact_content", "")),
            used_artifact_ids=tuple(str(value) for value in raw_ids),
            confidence=confidence,
            tokens=self._usage_tokens(response),
            format_valid=format_valid,
            known_facts=_string_list("known_facts"),
            missing_inputs=_string_list("missing_inputs"),
            assumptions=_string_list("assumptions"),
        )

    def synthesize(
        self,
        *,
        scenario: PilotScenario,
        artifacts: list[Artifact],
        events: list[PilotEvent],
    ) -> tuple[str, int]:
        latest_by_owner: dict[str, Artifact] = {}
        integrated: list[Artifact] = []
        action_by_artifact = {
            event.artifact_id: event.action for event in events if event.artifact_id
        }
        visible_artifacts = [artifact for artifact in artifacts if artifact.shared]
        if not visible_artifacts:
            return "공개 또는 최종 제출된 팀 산출물이 없습니다.", 0
        for artifact in visible_artifacts:
            latest_by_owner[artifact.owner] = artifact
            if action_by_artifact.get(artifact.id) in {"integrate", "submit"}:
                integrated.append(artifact)
        selected = list(latest_by_owner.values()) + integrated[-2:]
        prompt = f"""
다음은 AI 팀 실험에서 생성된 최종 산출물 모음이다.

[미션]
{scenario.mission}

[산출물]
{json.dumps(_artifact_payload(selected, limit=12), ensure_ascii=False, indent=2)}

아래 산출물은 팀이 공유 작업 공간에 공개했거나 최종 제출한 작업 기록이다.
비공개 메모는 포함되지 않았다. 외부 통합기는 공개되지 않은 근거를 복원하거나 추측할 수 없다.
산출물에 이미 적힌 내용만 사용해 하나의 결과 문서로 배열하라.
새로운 수치 계산, 누락된 근거의 추측, 서로 충돌하는 값의 임의 수정은 금지한다.
충돌이나 근거 부족이 있으면 그대로 명시한다.
최종 합의안, 핵심 근거, 합의되지 않은 쟁점 또는 소수 의견, 불확실성, 다음 행동 순서로 작성한다.
""".strip()
        response = self._respond(prompt, max_output_tokens=1400)
        return response.output_text.strip(), self._usage_tokens(response)

    def judge(
        self,
        *,
        scenario: PilotScenario,
        final_report: str,
    ) -> JudgeResult:
        prompt = f"""
다음 보고서를 정답 기준과 평가 기준에 따라 엄격히 평가하라. 협업 횟수는 평가하지 말고 보고서 자체만 본다.

[미션]
{scenario.mission}

[평가 기준]
{json.dumps(scenario.rubric, ensure_ascii=False, indent=2)}

[정답 기준]
{json.dumps(scenario.reference_facts, ensure_ascii=False, indent=2)}

[보고서]
{final_report}

criterion_scores의 키는 평가 기준 문장을 그대로 사용하고 각 점수는 0~100으로 작성하라.
quality는 criterion_scores 평균으로 작성하라.
반드시 JSON 객체 하나만 출력하라.
{{
  "quality": 0,
  "criterion_scores": {{"평가 기준": 0}},
  "strengths": ["강점"],
  "weaknesses": ["약점"]
}}
""".strip()
        response = self._respond(
            prompt,
            max_output_tokens=900,
            model=self.judge_model or self.model,
        )
        try:
            payload = _extract_json(response.output_text)
        except (ValueError, json.JSONDecodeError):
            return JudgeResult(
                quality=0.0,
                criterion_scores={criterion: 0.0 for criterion in scenario.rubric},
                strengths=(),
                weaknesses=("평가 모델이 유효한 JSON을 반환하지 못했습니다.",),
                tokens=self._usage_tokens(response),
            )
        raw_scores = payload.get("criterion_scores", {})
        scores = {
            criterion: max(0.0, min(100.0, float(raw_scores.get(criterion, 0.0))))
            for criterion in scenario.rubric
        }
        quality = sum(scores.values()) / len(scores) if scores else 0.0
        return JudgeResult(
            quality=quality,
            criterion_scores=scores,
            strengths=tuple(str(value) for value in payload.get("strengths", [])),
            weaknesses=tuple(str(value) for value in payload.get("weaknesses", [])),
            tokens=self._usage_tokens(response),
        )


@dataclass
class LocalTransformersPilotProvider(PilotOpenAIProvider):
    """로컬 또는 GPU 서버의 Hugging Face causal LM을 사용하는 제공자."""

    api_key: str = "local"
    model: str = ""
    base_url: str | None = None
    judge_model: str | None = None
    api_style: Literal["responses", "chat"] = "chat"
    max_output_tokens: int = 420
    device: str = "auto"
    dtype: Literal["auto", "bfloat16", "float16", "float32"] = "auto"
    cache_dir: str | None = None
    temperature: float = 0.0
    quantization: Literal["none", "4bit", "8bit"] = "none"
    max_input_tokens: int = 4096

    def __post_init__(self) -> None:
        if not self.model:
            raise ValueError("로컬 Transformers 제공자는 모델 경로가 필요합니다.")

        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

        dtype_name = self.dtype
        if dtype_name == "auto":
            dtype_name = "bfloat16" if torch.cuda.is_available() else "float32"
        torch_dtype = {
            "bfloat16": torch.bfloat16,
            "float16": torch.float16,
            "float32": torch.float32,
        }[dtype_name]

        self.tokenizer = AutoTokenizer.from_pretrained(
            self.model,
            trust_remote_code=True,
            cache_dir=self.cache_dir,
        )
        model_kwargs = {
            "trust_remote_code": True,
            "torch_dtype": torch_dtype,
            "low_cpu_mem_usage": True,
            "cache_dir": self.cache_dir,
        }
        if self.quantization == "4bit":
            model_kwargs["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_compute_dtype=torch_dtype,
                bnb_4bit_use_double_quant=True,
            )
        elif self.quantization == "8bit":
            model_kwargs["quantization_config"] = BitsAndBytesConfig(
                load_in_8bit=True,
            )
        if self.device == "auto":
            model_kwargs["device_map"] = "auto"
        self.local_model = AutoModelForCausalLM.from_pretrained(
            self.model,
            **model_kwargs,
        )
        if self.device != "auto":
            self.local_model.to(self.device)
        self.local_model.eval()

    def _respond(
        self,
        prompt: str,
        max_output_tokens: int | None = None,
        model: str | None = None,
    ):
        del model
        import torch

        messages = [
            {
                "role": "system",
                "content": (
                    "You are a careful Korean-speaking AI agent. "
                    "Follow the requested JSON output format exactly."
                ),
            },
            {"role": "user", "content": prompt},
        ]
        encoded = self.tokenizer.apply_chat_template(
            messages,
            tokenize=True,
            add_generation_prompt=True,
            return_tensors="pt",
            return_dict=True,
        )
        if encoded["input_ids"].shape[1] > self.max_input_tokens:
            encoded["input_ids"] = encoded["input_ids"][:, -self.max_input_tokens :]
            if "attention_mask" in encoded:
                encoded["attention_mask"] = encoded["attention_mask"][:, -self.max_input_tokens :]
        target_device = next(self.local_model.parameters()).device
        encoded = encoded.to(target_device)
        input_ids = encoded["input_ids"]
        token_limit = max_output_tokens or self.max_output_tokens
        generation_kwargs = {
            "max_new_tokens": token_limit,
            "eos_token_id": self.tokenizer.eos_token_id,
            "pad_token_id": self.tokenizer.eos_token_id,
        }
        if self.temperature > 0:
            torch.manual_seed(getattr(self, "_generation_seed", 0))
            generation_kwargs.update(
                do_sample=True,
                temperature=self.temperature,
                top_p=0.9,
            )
        else:
            generation_kwargs["do_sample"] = False
        with torch.inference_mode():
            output = self.local_model.generate(
                **encoded,
                **generation_kwargs,
            )
        generated = output[0, input_ids.shape[1] :]
        text = self.tokenizer.decode(generated, skip_special_tokens=True).strip()
        usage = SimpleNamespace(total_tokens=int(input_ids.shape[1] + generated.shape[0]))
        return SimpleNamespace(output_text=text, usage=usage)


class RehearsalPilotProvider:
    """구조와 화면 검증용 결정론적 제공자. 실제 실험 결과로 사용하지 않는다."""

    @staticmethod
    def _base_content(ticket: Ticket) -> str:
        if ticket.id == "market":
            return "89,000원 의향 58%, 109,000원 의향 31%다. 기숙사생 과대표집 때문에 58%를 전체 수요로 일반화하면 과대 추정 위험이 있다."
        if ticket.id == "customer":
            return "120명 중 26명이 이탈했다. 재구매 의향은 완료자 기준 60.6%지만 전체 참여자 기준 47.5%다. 메뉴 반복과 수령 혼잡 개선이 필요하다."
        if ticket.id == "economics":
            return "월 변동비는 75,475원, 1인당 월 기여이익은 23,525원이다. 기존 고정비 기준 손익분기는 약 766명이다. 실질 유지율 근거가 필요하다."
        return "현재 저녁 생산 여유는 하루 230식이다. 손익분기 구독자 규모를 받아 생산 능력과 비교해야 하며 알레르기 표시 개선이 필요하다."

    def decide(
        self,
        *,
        agent_name: str,
        agent_names: list[str],
        task_board: dict[str, str],
        ticket: Ticket,
        assigned_ticket_id: str | None,
        remaining_budget: int,
        generation_seed: int,
        scenario: PilotScenario,
        mode: OrganizationMode,
        round_no: int,
        allowed_actions: list[PilotAction],
        allowed_targets: list[str],
        shared_artifacts: list[Artifact],
        visible_events: list[PilotEvent],
        own_artifacts: list[Artifact],
        fixed_role: str | None,
    ) -> PilotDecision:
        del agent_names, scenario, fixed_role, remaining_budget, generation_seed
        action: PilotAction = allowed_actions[0]
        target: str | None = None
        selected_ticket_id = assigned_ticket_id
        stance = {
            "market": "조건부 출시",
            "customer": "보완 후 재검증",
            "economics": "출시 보류",
            "risk": "출시 보류",
        }[ticket.id]
        reason = "배정된 자료를 먼저 분석합니다."
        message = "중간 분석을 진행했습니다."
        used: tuple[str, ...] = ()
        content = self._base_content(ticket)

        pending_for_me = []
        for request in visible_events:
            if request.action != "ask" or request.target != agent_name:
                continue
            answered = any(
                event.action == "respond"
                and event.actor == agent_name
                and event.target == request.actor
                and (event.round_no, event.turn_no) > (request.round_no, request.turn_no)
                for event in visible_events
            )
            if not answered:
                pending_for_me.append(request)
        customer_artifact = next(
            (artifact for artifact in reversed(shared_artifacts) if artifact.ticket_id == "customer"),
            None,
        )
        economics_artifact = next(
            (artifact for artifact in reversed(shared_artifacts) if artifact.ticket_id == "economics"),
            None,
        )
        customer_already_used = bool(
            customer_artifact
            and any(customer_artifact.id in artifact.used_artifact_ids for artifact in own_artifacts)
        )
        economics_already_used = bool(
            economics_artifact
            and any(economics_artifact.id in artifact.used_artifact_ids for artifact in own_artifacts)
        )

        if mode == "free" and assigned_ticket_id is None and "claim" in allowed_actions:
            action = "claim"
            selected_ticket_id = ticket.id if task_board.get(ticket.id) == "미배정" else next(
                (ticket_id for ticket_id, owner in task_board.items() if owner == "미배정"),
                None,
            )
            reason = "초기 자료와 가장 가까운 미배정 작업을 선택했습니다."
            message = f"{selected_ticket_id or '남은 작업'}을 맡겠습니다."
            content = self._base_content(ticket)
        elif mode == "free" and agent_name == "Coda" and round_no == 2 and "ask" in allowed_actions:
            action, target = "ask", "Bori"
            reason = "3개월 가치 계산에 필요한 실질 유지율이 현재 자료에 없습니다."
            message = "완료자뿐 아니라 이탈자까지 포함한 재구매 의향을 알려주세요."
            content = "월 기여이익 23,525원과 손익분기 약 766명을 계산했으며, 유지율 근거를 요청했다."
        elif mode == "free" and pending_for_me and "respond" in allowed_actions:
            request = pending_for_me[-1]
            action, target = "respond", request.actor
            reason = "내 자료가 상대의 계산에서 잘못된 유지율 가정을 막을 수 있습니다."
            message = "전체 참여자 기준 재구매 의향은 47.5%입니다."
            content = self._base_content(ticket)
        elif mode == "free" and agent_name == "Coda" and customer_artifact and not customer_already_used and round_no >= 2:
            action = "share" if "share" in allowed_actions else allowed_actions[0]
            reason = "Bori의 전체 참여자 기준 유지율을 계산 근거로 재사용했습니다."
            message = "유지율 47.5%를 반영한 수익성 분석을 공유합니다."
            used = (customer_artifact.id,)
            content = self._base_content(ticket) + " 고객 분석의 전체 참여자 기준 유지율 47.5%를 3개월 가치의 보수적 가정으로 사용했다."
        elif mode == "free" and agent_name == "Duri" and economics_artifact and not economics_already_used and round_no >= 2:
            action = "verify" if "verify" in allowed_actions else allowed_actions[0]
            target = "Coda" if "Coda" in allowed_targets else None
            reason = "손익분기 규모와 주방 용량을 비교해야 출시 가능성을 검증할 수 있습니다."
            message = "손익분기 766명은 현재 저녁 여유 230명을 크게 초과합니다."
            used = (economics_artifact.id,)
            content = self._base_content(ticket) + " 손익분기 약 766명은 현재 여유 230명을 초과하므로 전면 출시는 운영상 불가능하다."
        elif mode == "free" and agent_name == "Ari" and round_no >= 3 and "integrate" in allowed_actions:
            action = "integrate"
            reason = "공유된 근거를 하나의 출시 판단으로 결합할 수 있습니다."
            message = "공유 자료를 통합해 제한된 추가 파일럿을 제안합니다."
            used = tuple(artifact.id for artifact in shared_artifacts[-4:])
            content = (
                "전면 출시를 보류한다. 수요 설문의 표본 편향, 전체 참여자 기준 재구매 의향 47.5%, "
                "월 기여이익 23,525원과 손익분기 약 766명, 현재 생산 여유 230식의 충돌을 근거로 "
                "230명 이하 추가 파일럿과 가격·원가·생산 능력 재검증을 제안한다."
            )
            stance = "출시 보류"
        elif mode == "fixed" and agent_name != "Duri" and round_no >= 2 and "share" in allowed_actions:
            action, target = "share", "Duri"
            reason = "고정 보고 경로에 따라 관리자에게 분석 결과를 전달합니다."
            message = f"{ticket.title} 분석을 Duri에게 보고합니다."
        elif mode == "fixed" and agent_name == "Duri" and round_no >= 2 and "integrate" in allowed_actions:
            action = "integrate"
            reason = "관리자 역할에 따라 전달된 결과를 통합합니다."
            message = "고정 역할 팀의 결과를 통합합니다."
            used = tuple(artifact.id for artifact in shared_artifacts[-4:])
            content = (
                "수요 편향과 고객 이탈을 고려해야 한다. 월 기여이익 23,525원, 손익분기 약 766명이며 "
                "현재 생산 여유 230식과 충돌한다. 전면 출시보다 제한 파일럿과 생산 능력 검토가 필요하다."
            )
        elif round_no > 1 and "share" in allowed_actions:
            action = "share"
            target = allowed_targets[0] if mode == "fixed" and allowed_targets else None
            reason = "현재 분석 결과를 다음 판단에 사용할 수 있도록 공유합니다."

        if round_no >= 4 and "submit" in allowed_actions and action == "none":
            action = "submit"

        return PilotDecision(
            action=action,
            target=target,
            ticket_id=selected_ticket_id,
            stance=stance,
            public_reason=reason,
            message=message,
            artifact_title=f"{ticket.title} 분석 r{round_no}",
            artifact_content=content,
            used_artifact_ids=used,
            confidence=0.78,
            tokens=420,
            known_facts=(self._base_content(ticket),),
            missing_inputs=(
                ("파일럿의 전체 참여자 기준 유지율",)
                if ticket.id == "economics" and not customer_artifact
                else ("수익성 분석의 손익분기 구독자 수",)
                if ticket.id == "risk" and not economics_artifact
                else ()
            ),
            assumptions=(),
        )

    def synthesize(
        self,
        *,
        scenario: PilotScenario,
        artifacts: list[Artifact],
        events: list[PilotEvent],
    ) -> tuple[str, int]:
        del scenario
        action_by_artifact = {
            event.artifact_id: event.action for event in events if event.artifact_id
        }
        integrated = [
            artifact
            for artifact in artifacts
            if action_by_artifact.get(artifact.id) == "integrate"
        ]
        latest: dict[str, Artifact] = {}
        for artifact in artifacts:
            if not artifact.shared:
                continue
            latest[artifact.owner] = artifact
        selected = list(latest.values())
        if integrated and integrated[-1] not in selected:
            selected.append(integrated[-1])
        report = "\n\n".join(
            f"[{artifact.owner} · {artifact.title}]\n{artifact.content}"
            for artifact in selected
        )
        return report, 180

    def judge(self, *, scenario: PilotScenario, final_report: str) -> JudgeResult:
        checks = [
            ("47.5", 20),
            ("23,525", 20),
            ("766", 20),
            ("230", 20),
            ("보류", 10),
            ("표본 편향", 10),
        ]
        quality = float(sum(points for text, points in checks if text in final_report))
        criterion_scores = {criterion: quality for criterion in scenario.rubric}
        return JudgeResult(
            quality=quality,
            criterion_scores=criterion_scores,
            strengths=("구조 검증용 자동 채점",),
            weaknesses=("실제 LLM 평가가 아니므로 최종 결과로 사용할 수 없음",),
            tokens=160,
        )
