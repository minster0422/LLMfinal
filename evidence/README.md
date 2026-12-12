# Agent Arena 실험 데이터

최종 제출본의 `evidence/results/`에는 보고서와 README의 수치를 다시 계산하는 데 필요한 원본 실행 JSON을 선별해 넣었다. `python reproduce.py`를 실행하면 이 데이터에서 결과표와 그림을 다시 생성한다.

포함된 핵심 파일:

- `granular_comparison_quick_20261129.json`, `granular_comparison_more_20261129.json`: 단독, 고정 역할, 자유 조직 비교
- `shared_visibility_ablation_20261129.json`, `shared_visibility_ablation_more_20261129.json`: 공유 상태 즉시 갱신과 라운드 지연 비교
- `granular_free_pilot_20261129.json`, `.jsonl`: 대표 자유 조직 실행과 단계별 기록
- `final_order_check_20261201.json`: 조건 실행 순서를 바꾼 확인 실험

`evidence/environment/`에는 실제 서버의 Python, GPU, 주요 패키지 정보를 기록했다. 모델 가중치, Hugging Face 캐시, 가상환경은 용량과 배포 조건 때문에 포함하지 않는다.

아래 내용은 로컬 개발 작업 폴더에 보존한 전체 증거 구조에 대한 기록이다. 공개 제출본에는 재현에 필요한 결과와 환경 정보만 포함한다.

이 폴더는 2026년 11월 27일부터 12월 3일까지 진행한 Agent Arena 실험의 원본 다운로드 파일, 해제본, 서버 환경 정보를 보존한다. 모델 가중치, Hugging Face 캐시, 가상환경은 포함하지 않는다.

## 디렉터리 구조

```text
evidence/
├─ raw/
│  ├─ server_export/       # Elice 인스턴스 최종 회수본과 원본 SHA256
│  ├─ early_pilots/        # 초기 실패와 granular 전환 과정
│  ├─ comparisons/         # solo / fixed roles / free organization 비교
│  └─ ablations/           # 공유 상태 즉시·지연 갱신 비교
├─ extracted/
│  ├─ server_export_20261203_161926/
│  ├─ server_source_20261203/       # 서버에서 실제 실행한 소스 스냅샷 해제본
│  ├─ early_pilots/
│  ├─ comparisons/
│  └─ ablations/
├─ manifests/
│  ├─ SHA256SUMS.txt       # 다운로드 원본 무결성
│  └─ INVENTORY.csv        # 실험 단계와 파일 용도
├─ presentation_feedback/  # 발표 음성 구간, 전사, 교수님 피드백 반영표
└─ verify_evidence.ps1     # 원본 및 서버 내부 체크섬 검증
```

`raw/`는 다운로드 당시 원본이므로 수정하지 않는다. 분석할 때는 `extracted/`의 파일을 사용한다.

## 가장 중요한 결과

최종 서버 회수본의 결과는 다음 폴더에 있다.

```text
extracted/server_export_20261203_161926/results_tree/
```

주요 파일:

- `granular_free_pilot_20261129.json` 및 `.jsonl`: granular action으로 전환한 대표 자율 조직 실행
- `granular_comparison_quick_20261129.json`: 세 조직 조건의 빠른 비교
- `granular_comparison_more_20261129.json`: 추가 시드 비교
- `final_order_check_20261201.json`: 실행 순서 변경 확인
- `shared_visibility_ablation_20261129.json`: 공동 상태 즉시·지연 조건 비교
- `shared_visibility_ablation_more_20261129.json`: 공유 상태 실험 추가 시드

초기 실패는 삭제하지 않았다. `early_pilots`는 전체 JSON 생성, tool-call protocol, single-step action이 왜 실패했고 granular action으로 좁힌 뒤 왜 성공했는지 복기하는 근거다.

## 서버 환경

다음 위치에 실제 실행 환경이 기록되어 있다.

```text
extracted/server_export_20261203_161926/environment/
```

핵심 환경:

- Python 3.10.14
- PyTorch 2.14.1+cu130
- Transformers 4.57.6
- Accelerate 1.15.0
- bitsandbytes 0.50.2
- Pydantic 2.14.4
- NVIDIA A100 80GB PCIe의 MIG 1g.10gb 인스턴스

전체 패키지는 `pip-freeze.txt`에서 확인한다.

## 무결성 검증

프로젝트 루트에서 PowerShell로 실행한다.

```powershell
powershell -ExecutionPolicy Bypass -File .\evidence\verify_evidence.ps1
```

성공 시 마지막에 다음과 같은 메시지가 나온다.

```text
EVIDENCE_OK: ... raw files and ... server-export files verified.
```

## 재현 순서

1. `extracted/server_export_20261203_161926/source_snapshot.tar.gz`를 별도 임시 폴더에 해제한다.
2. `environment/pip-freeze.txt`와 `requirements_server.txt`를 참고해 Python 3.10 환경을 만든다.
3. Qwen2.5-7B-Instruct를 4-bit 설정으로 준비한다. 모델 파일은 저장소에 포함하지 않는다.
4. 단일 granular pilot을 실행해 도구 호출과 게임 구조 검증을 확인한다.
5. 조직 조건 비교 runner로 solo, fixed roles, free organization을 같은 seed에서 실행한다.
6. 공유 상태 ablation runner로 immediate와 delayed visibility를 비교한다.
7. 생성된 JSON, JSONL, 로그를 기존 `results_tree`와 같은 스키마로 저장한다.

정확한 실행 명령은 최종 제출용 코드가 동결될 때 프로젝트 루트 README에 한 번 더 정리한다.

## 서버 코드와 로컬 코드

`extracted/server_source_20261203/`은 서버 회수본에 들어 있던 `source_snapshot.tar.gz`를 해제한 읽기용 사본이다. 현재 로컬 코드와의 비교 결과는 `manifests/SERVER_SOURCE_DIFF_20261204.md`에 기록했다. 최종 제출 코드를 정할 때 서버에서 실제 실행된 소스를 근거로 사용하되, 현재 로컬의 개선 내용을 무조건 덮어쓰지 않는다.

## GitHub 반영 원칙

포함:

- 실행 코드와 테스트
- 작은 결과 JSON·JSONL·로그
- 환경 정보와 해시 manifest
- 대표 게임과 오프라인 데모

제외:

- 모델 가중치와 Hugging Face 캐시
- 가상환경
- `__pycache__`, pytest cache
- 비밀번호, API key, `.env`
- 중복된 서버 배포용 ZIP과 staging 디렉터리

`raw/` 원본은 전체 용량이 작아 보존 가능하지만, 공개 저장소에 올리기 전 민감 정보 검사를 다시 수행한다.
