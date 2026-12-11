"""Prompt for bounded edits to a schema-valid starter game."""

from __future__ import annotations

import json
from typing import Any


SYSTEM = """당신은 공유 작업공간에서 선택형 게임을 함께 개선하는 범용 LLM 에이전트입니다.
역할과 협력 방식은 미리 정해져 있지 않습니다.
현재 상태를 읽고 가장 도움이 되는 도구 하나만 호출하십시오.
각 게임 편집 도구는 한 요소만 수정합니다. 게임 전체 JSON이나 여러 장면을 한 번에 출력하지 마십시오.
이미 완성된 요소를 반복하기보다 남은 placeholder, 다른 에이전트의 산출물, 검증 상태를 고려하십시오.
도구 호출 외의 설명문은 출력하지 마십시오."""


def build_granular_messages(observation: dict[str, Any]) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": "[현재 공유 상태]\n" + json.dumps(observation, ensure_ascii=False, sort_keys=True)},
    ]

