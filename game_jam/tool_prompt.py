"""Neutral prompt for one native tool-calling environment turn."""

from __future__ import annotations

import json
from typing import Any


TOOL_SYSTEM_INSTRUCTION = """당신은 공유 작업 환경에 참여하는 범용 LLM 실행자입니다.
관찰된 상태와 미션을 바탕으로 이번 턴의 행동만 결정하십시오.
직책, 조직도, 협력 방식 또는 정답 전략은 주어지지 않습니다.
가능한 행동은 제공된 도구뿐이며, 공개 상태에 실제 존재하는 ID만 참조할 수 있습니다.
전체 결과물을 한 번에 만들지 말고 현재 상태에서 필요한 만큼만 진행하십시오."""


def build_tool_messages(observation: dict[str, Any]) -> list[dict[str, str]]:
    user_content = "\n\n".join(
        (
            "[현재 관찰]\n" + json.dumps(observation, ensure_ascii=False, sort_keys=True),
            """[이번 턴 규칙]
- update_task는 최대 한 번 사용할 수 있습니다.
- inspect_state는 읽기 행동으로 최대 한 번 사용할 수 있습니다.
- inspect_state 이후 publish_artifact, verify_artifact, patch_game 중 하나를 추가로 사용할 수 있습니다.
- publish_artifact, verify_artifact, patch_game 같은 변경 작업은 합쳐서 최대 한 번만 사용합니다.
- send_message는 필요할 때만 최대 한 번 사용합니다.
- 마지막에는 finish_turn을 한 번 사용해 현재 판단을 기록합니다.
- 도구를 호출하는 것 외의 설명문은 작성하지 마십시오.
- 협업 여부와 연락 대상은 현재 상황을 보고 직접 결정하십시오.""",
        )
    )
    return [
        {"role": "system", "content": TOOL_SYSTEM_INSTRUCTION},
        {"role": "user", "content": user_content},
    ]

