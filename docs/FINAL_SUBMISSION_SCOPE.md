# 최종 제출 코드 범위

기준일: 2026년 12월 4일

## 제출본의 한 문장 정의

`game_jam/`의 세분화된 편집 도구와 validator를 사용하여 같은 Qwen2.5-7B-Instruct 모델이 단독, 고정 역할, 자유 조직 조건에서 작은 선택형 게임을 완성하게 하고, 조직 조건과 공유 상태 가시성에 따른 행동·토큰·시간 차이를 비교하는 코드입니다.

## 정식 실행 경로

1. `run_game_jam_granular_pilot.py`
   - 대표 자유 조직 실행
   - 실제 게임 JSON과 단계별 trace 저장
2. `run_game_jam_comparison.py`
   - 단독, 고정 역할, 자유 조직의 공정 비교
3. `run_shared_visibility_ablation.py`
   - 자유 조직에서 즉시 갱신과 라운드 지연 비교

이 세 runner와 `game_jam/`이 최종 코드의 중심입니다.

## 제출본에 포함

- `game_jam/`: 게임 상태, 세분화 도구, prompt, Qwen adapter, validator
- `arena/`: 최종 Qwen adapter가 재사용하는 로컬 Transformers provider와 자료형
- `tests/`: 최종 granular, comparison, validator, 품질 집계 경로의 선별 테스트
- 위 세 개의 정식 runner
- `requirements.txt`, `requirements_server.txt`
- `demo/Agent_Arena_Integrated_Demo.html`
- `evaluation/`: 블라인드 평가 화면, 매핑, 사용법
- `scripts/`: 평가 패킷 생성과 평가 결과 집계
- 대표 게임 JSON과 핵심 원본 실험 결과
- 재현 환경 정보
- README와 관련 연구·실험 설계 문서

## 원본 프로젝트에는 보존하지만 clean 제출본에서 제외

- `*_staging*/`: 서버 배포 과정의 중간 복사본
- 루트의 `*.zip`: 반복 배포 archive
- `analysis_run1`, `analysis_run2`, `analysis_run3`: 초기 파일럿 분석
- `pilot_results_rehearsal*.json`: 결정론적 리허설 결과
- `app.py`, `pilot_app.py`, `run_pilot.py`: 최종 게임 과제 이전의 범용 프로토타입 UI와 runner
- native/single-step/초기 arena engine 전용 테스트: 개발 폴더에는 보존하되 clean 제출본 테스트에서는 제외
- `run_game_jam_llm_smoke.py`, native/single-step runner: 형식 오류를 해결하기 위한 중간 단계
- 모델 weight, Hugging Face cache, 가상환경
- 발표 녹음과 개인 transcript

제외는 삭제가 아니다. 전체 개발 이력과 원본 증거는 기존 `agent_arena/evidence/`와 작업 폴더에 그대로 보존합니다.

## 제출 전 검증

```powershell
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
python scripts\build_blind_quality_evaluation.py
```

확인 항목:

- 전체 개발 폴더 93개 테스트 통과
- clean 제출본에서 선별한 최종 실행 경로 테스트 통과
- 통합 데모의 플레이, 생성 과정, 고정 틀 탭 표시
- 블라인드 평가 화면에서 8개 고유 게임 표시
- API key, 비밀번호, 이메일 등 민감정보 미포함
- 원본 결과 JSON과 보고서 수치 일치

## 패키지 생성

```powershell
python scripts\build_submission_package.py
```

생성물은 `dist/AgentArena_20221275_이민성_최종/`, ZIP archive, archive SHA-256 파일입니다. 기존 작업 폴더를 변경하거나 삭제하지 않습니다.
