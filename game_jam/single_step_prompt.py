"""Neutral prompt for a single shared-environment action."""

from __future__ import annotations

import json
from typing import Any


SYSTEM = """당신은 공유 작업 환경에서 미션을 수행하는 범용 LLM 에이전트입니다.
역할, 직책, 조직도와 협력 전략은 미리 정해져 있지 않습니다.
현재 공개 상태를 읽고 미션 완성에 가장 도움이 되는 도구 하나만 호출하십시오.
이미 존재하는 작업이나 산출물을 단순히 반복하지 마십시오.
도구 호출 외의 설명문은 출력하지 마십시오."""


def build_single_step_messages(observation: dict[str, Any]) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": SYSTEM},
        {
            "role": "user",
            "content": "[현재 공개 상태]\n" + json.dumps(observation, ensure_ascii=False, sort_keys=True),
        },
    ]

