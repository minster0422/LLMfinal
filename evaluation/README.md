# 블라인드 게임 품질 평가

구조 검증과 내용 품질을 분리하기 위한 로컬 평가 자료입니다.

## 생성

프로젝트 루트에서 실행합니다.

```powershell
python agent_arena\scripts\build_blind_quality_evaluation.py
```

생성 파일:

- `blind_quality_evaluation.html`: 평가자에게 전달하는 파일
- `blind_id_mapping.csv`: 조건·시드 매핑이므로 평가가 끝날 때까지 평가자에게 전달하지 않음

현재 패킷은 조직 비교 본 실험 12회에서 완전히 동일한 게임을 SHA-256으로 중복 제거한 뒤, 고정 시드로 순서를 섞어 만듭니다. 동일한 단독 조건 결과 4개처럼 내용이 완전히 같은 결과를 여러 번 평가해 평균을 왜곡하지 않기 위함입니다.

## 평가 항목

각 게임을 1점에서 5점으로 평가합니다.

1. 이야기 일관성
2. 선택지의 의미
3. 장면과 엔딩의 연결
4. 흥미

평가 화면은 조건명을 보여주지 않으며 점수는 브라우저 localStorage에 임시 저장됩니다. 평가자는 마지막에 CSV를 내려받아 전달합니다.

## 권장 절차

1. 가능하면 프로젝트 내용을 모르는 평가자 2명에게 HTML만 전달합니다.
2. 각 평가자가 만든 CSV를 따로 보존합니다.
3. 두 평가자의 점수 평균과 평가자 간 차이를 계산합니다.
4. 마지막에 `blind_id_mapping.csv`와 결합하여 조건별로 비교합니다.

## 평가 결과 집계

두 평가자의 CSV를 같은 폴더에 둔 뒤 실행합니다.

```powershell
python agent_arena\scripts\aggregate_blind_quality_scores.py `
  evaluator_a.csv evaluator_b.csv
```

`evaluation/aggregated/`에 다음 파일이 생성됩니다.

- `quality_scores_detail.csv`: 평가자별 원점수
- `quality_scores_by_game.csv`: 고유 게임별 평균
- `quality_scores_by_condition.csv`: 조건별 평균과 표준편차
- `evaluator_agreement.csv`: 평가자 쌍의 평균 절대 점수 차이
- `QUALITY_EVALUATION_REPORT.md`: 보고서에 옮길 수 있는 요약

집계는 동일 게임을 반복 실행 횟수만큼 가중하지 않습니다. 완전히 같은 결과를 여러 독립 품질 표본처럼 세는 의사 반복을 피하기 위해 고유 게임을 한 번씩 계산합니다.

현재 12회 실행은 독립적인 12개 콘텐츠를 뜻하지 않습니다. greedy decoding과 같은 입력 때문에 일부 게임이 완전히 동일하므로, 고유 게임 수를 함께 보고해야 합니다.

## 평가자에게 전달할 파일

`share/AgentArena_블라인드평가_공유용_20261205.zip`만 전달하면 됩니다. 이 ZIP에는 평가 화면과 평가자 안내문만 있으며, 조건을 공개하는 `blind_id_mapping.csv`는 포함하지 않았습니다.
