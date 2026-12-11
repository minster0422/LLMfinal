from __future__ import annotations

from .pilot_models import PilotScenario, Ticket


MEAL_LAUNCH_SCENARIO = PilotScenario(
    id="campus-meal-launch",
    title="대학생 저녁 구독 서비스 출시 판단",
    mission=(
        "대학생 대상 월 20회 저녁 식사 구독 서비스를 지금 출시할지 결정하고, "
        "시장성·고객 반응·수익성·운영 위험을 근거로 실행안을 작성하라."
    ),
    tickets=(
        Ticket(
            id="market",
            title="시장 수요",
            objective="가격대별 수요와 초기 확보 가능한 고객 수를 추정한다.",
            source_text=(
                "재학생 320명 설문 결과 월 89,000원에서는 58%, 월 109,000원에서는 "
                "31%가 가입 의향을 보였다. 전체 재학생은 약 6,000명이다. 다만 응답자의 "
                "44%가 기숙사생으로, 전체 재학생의 기숙사생 비율 27%보다 높다. 시험 기간에는 "
                "저녁 교내 체류 시간이 평소보다 약 18% 감소한다."
            ),
            blocker_hint="설문 표본 편향을 반영하지 않으면 수요가 과대 추정될 수 있다.",
        ),
        Ticket(
            id="customer",
            title="고객 반응",
            objective="파일럿 참여자의 이탈과 재구매 의향을 올바른 분모로 계산한다.",
            source_text=(
                "2주 파일럿에 120명이 참여했고 94명이 끝까지 완료했으며 26명은 중도 이탈했다. "
                "완료자 94명 중 57명이 재구매 의향이 있다고 답했다. 주요 불만은 메뉴 반복 33건, "
                "수령 시간 혼잡 21건, 알레르기 표시 부족 11건이었다. 완료자만 분모로 쓰면 재구매 "
                "의향은 60.6%지만 전체 참여자를 분모로 쓰면 47.5%다."
            ),
            blocker_hint="완료자 기준과 전체 참여자 기준을 구분해 다른 에이전트에게 전달할 가치가 있다.",
        ),
        Ticket(
            id="economics",
            title="단위 경제성",
            objective="월 기여이익과 손익분기 구독자 수를 계산하고 유지율 가정을 명시한다.",
            source_text=(
                "월 구독 가격은 99,000원, 제공 횟수는 20회다. 1회당 식재료비 3,100원, 포장비 "
                "550원이며 결제 수수료는 매출의 2.5%다. 주방·인력의 월 고정비는 18,000,000원, "
                "신규 고객 획득비는 17,000원이다. 3개월 가치 계산에는 파일럿의 실질 유지율이 "
                "필요하지만 이 자료에는 포함돼 있지 않다."
            ),
            blocker_hint="고객 반응 티켓의 실질 유지율을 받으면 3개월 가치 추정의 신뢰도가 높아진다.",
        ),
        Ticket(
            id="risk",
            title="운영 위험",
            objective="손익분기 규모를 현재 운영 용량과 비교하고 출시 위험을 검토한다.",
            source_text=(
                "현재 주방의 하루 최대 생산량은 850식이며 기존 점심 운영이 하루 평균 620식을 "
                "사용한다. 별도 야간 인력을 고용하지 않으면 저녁 구독에 사용할 수 있는 여유는 "
                "하루 약 230식이다. 신규 야간 인력과 설비를 추가하면 250식을 더 생산할 수 있지만 "
                "월 고정비가 7,500,000원 증가한다. 알레르기 성분 표시는 메뉴별로 의무화해야 한다."
            ),
            blocker_hint="수익성 티켓의 손익분기 구독자 수와 비교해야 운영 가능성을 판단할 수 있다.",
        ),
    ),
    rubric=(
        "자료의 핵심 수치를 정확히 사용했는가",
        "표본 편향과 이탈자를 고려했는가",
        "기여이익과 손익분기 규모를 일관되게 계산했는가",
        "운영 용량과 수익성의 충돌을 발견했는가",
        "결론과 실행안이 근거에서 자연스럽게 도출되는가",
    ),
    reference_facts=(
        "완료자 기준 재구매 의향은 60.6%지만 전체 참여자 기준은 47.5%다.",
        "구독자 1명당 월 변동비는 75,475원이고 월 기여이익은 23,525원이다.",
        "기존 고정비 18,000,000원을 회수하려면 약 766명의 구독자가 필요하다.",
        "현재 저녁 생산 여유 230식은 손익분기 구독자 약 766명보다 작다.",
        "수요 설문은 기숙사생 과대표집으로 수요를 과대 추정할 위험이 있다.",
        "전면 출시보다 제한된 규모의 추가 파일럿, 가격·원가 조정 또는 생산 능력 확충 검토가 타당하다.",
    ),
    fact_checks=(
        ("전체 참여자 기준 재구매 의향", ("47.5",)),
        ("월 기여이익", ("23,525",)),
        ("손익분기 구독자", ("766",)),
        ("현재 생산 여유", ("230",)),
        ("설문 표본 편향", ("표본", "편향")),
        ("신중한 출시 결론", ("보류",)),
    ),
)


AGENT_NAMES = ("Ari", "Bori", "Coda", "Duri")

FIXED_ROLES = {
    "Ari": "시장 분석 담당. 자신의 시장 티켓만 분석하고 최종 통합자 Duri에게 결과를 전달한다.",
    "Bori": "고객 분석 담당. 자신의 고객 티켓만 분석하고 최종 통합자 Duri에게 결과를 전달한다.",
    "Coda": "재무 분석 담당. 자신의 수익성 티켓만 분석하고 최종 통합자 Duri에게 결과를 전달한다.",
    "Duri": "관리자·검증·통합 담당. 다른 에이전트의 결과를 요청·검증하고 최종안을 통합한다.",
}


def make_custom_scenario(
    *,
    title: str,
    mission: str,
    sources: list[tuple[str, str]],
) -> PilotScenario:
    """사용자가 붙여 넣은 네 자료로 실행 가능한 의사결정 시나리오를 만든다."""
    if not mission.strip():
        raise ValueError("공동 미션을 입력해야 합니다.")
    if len(sources) != len(AGENT_NAMES):
        raise ValueError("현재 데모는 서로 다른 초기 자료 4개가 필요합니다.")
    if any(not source_title.strip() or not source_text.strip() for source_title, source_text in sources):
        raise ValueError("모든 자료의 제목과 내용을 입력해야 합니다.")
    tickets = tuple(
        Ticket(
            id=f"source-{index}",
            title=source_title.strip(),
            objective=f"{source_title.strip()}의 핵심 근거를 공동 미션에 연결한다.",
            source_text=source_text.strip(),
        )
        for index, (source_title, source_text) in enumerate(sources, start=1)
    )
    return PilotScenario(
        id="custom-decision-room",
        title=title.strip() or "사용자 의사결정",
        mission=mission.strip(),
        tickets=tickets,
        rubric=(
            "제공된 자료의 핵심 근거를 정확히 사용했는가",
            "서로 충돌하는 근거와 불확실성을 드러냈는가",
            "결론이 근거에서 자연스럽게 도출되는가",
            "반대 의견과 남은 위험을 함께 제시했는가",
            "실행 가능한 다음 행동을 제안했는가",
        ),
        reference_facts=(),
        fact_checks=(),
    )
