# Agent Arena

## 역할을 정하지 않아도 AI는 팀이 될까?

같은 범용 LLM을 사용하는 두 에이전트에게 직무를 정해 주지 않고, 하나의 선택형 게임을 함께 완성하게 한 멀티에이전트 실험 프로젝트입니다.

작은 과제에서는 자유 조직이 단독 수행이나 고정 역할보다 항상 우수하지는 않았습니다. 그러나 역할을 미리 나누지 않아도 에이전트들은 현재 공동 상태를 보고 서로 다른 편집을 선택해 실행 가능한 게임을 완성했습니다. 가장 분명한 차이는 **공동 작업 상태를 늦게 보여주었을 때 중복 행동과 비용이 크게 증가했다는 점**이었습니다.

![Agent Arena 통합 데모](demo/Agent_Arena_Integrated_Demo_preview.png)

## 핵심 결과

- 단독 수행, 고정 역할, 자유 조직을 4개 seed에서 비교한 12회 실행 모두 유효한 게임을 완성했습니다.
- 자유 조직은 평균 5.0회 행동, 9,823토큰, 28.76초로 과제를 완성했습니다.
- 공동 상태를 라운드 종료 후 갱신하면 평균 행동 수가 5.0회에서 9.0회로 증가했습니다.
- 같은 조건에서 토큰은 9,805에서 17,797로, 시간은 30.32초에서 50.87초로 증가했습니다.
- 직접 메시지나 도움 요청은 대표 실행에서 나타나지 않았습니다. 따라서 본 결과는 사회적 협력의 증명보다 **공유 상태를 이용한 자율적 작업 분화**로 해석합니다.

## 프로젝트 질문

일반적인 멀티에이전트 시스템은 분석가, 작성자, 검증자처럼 역할과 처리 순서를 사람이 미리 지정합니다. 하지만 같은 범용 LLM과 도구를 사용하는 에이전트라면, 현재 남은 일을 보고 스스로 다음 행동을 선택할 수도 있습니다.

이 프로젝트는 다음 질문을 작은 실행 환경에서 확인합니다.

> 동일한 범용 LLM과 도구를 가진 에이전트들은 정해진 역할 없이도 공유 작업 상태를 보고 하나의 실행 가능한 산출물을 분업해 완성할 수 있는가?

## 선택형 게임을 과제로 사용한 이유

비교 과제는 LLM의 자연어 생성 능력이 필요하면서도 완성 여부를 코드로 검증할 수 있어야 합니다. 선택형 게임은 제목, 장면, 선택지, 엔딩을 LLM이 작성하지만 다음 구조 조건은 결정론적으로 검사할 수 있습니다.

- 모든 장면과 엔딩 참조가 유효한가
- 시작 장면에서 필요한 엔딩까지 도달 가능한가
- 종료되지 않는 순환 구간이 없는가
- 자원 변화가 허용 범위를 벗어나지 않는가
- 필수 설명과 효과가 누락되지 않았는가

모든 조건은 장면 2개와 엔딩 2개인 같은 골격에서 시작합니다. 노드 수와 연결 규칙은 고정하고, 제목·주제·장면·선택지·엔딩 문장은 LLM이 생성합니다. 조건마다 다른 규모의 결과물을 만들어 비용 비교가 왜곡되는 것을 막기 위한 설정입니다.

## 비교 조건

| 조건 | 구성 |
|---|---|
| `solo` | 한 에이전트가 모든 편집을 순차 수행 |
| `fixed_roles` | 두 에이전트가 사용할 편집 범주를 사전에 분리 |
| `free_organization` | 역할 없이 현재 공동 상태와 남은 작업을 보고 행동 선택 |

자유 조직 조건에서는 두 에이전트가 같은 도구를 사용할 수 있습니다. 에이전트 처리 순서는 seed에 따라 바뀌며, 한 에이전트의 유효한 편집은 공식 게임 상태에 반영됩니다. 다음 에이전트는 갱신된 상태를 보고 아직 끝나지 않은 편집을 선택합니다.

## 시스템 구성

```text
현재 게임 상태와 남은 작업
          │
          ▼
  LLM 에이전트가 편집 도구 선택
          │
          ▼
작은 단위의 편집 적용과 구조 검증
          │
     ┌────┴────┐
     │         │
   유효       무효
     │         │
공식 상태 갱신  오류 기록 후 다음 행동 계속
     │
     ▼
다음 에이전트가 최신 상태 확인
```

최종 구현은 한 번의 모델 호출에서 큰 JSON 전체를 생성하지 않습니다. 다음과 같은 작은 편집 도구 중 하나를 선택하도록 제한합니다.

- `set_game_concept`: 제목, 주제, 예상 시간, 자원 명칭 편집
- `edit_scene`: 한 장면과 두 선택지 편집
- `edit_ending`: 한 엔딩 편집
- `update_task`: 작업 생성과 점유 상태 기록

각 편집 직후 validator를 실행하고, 이미 완성된 편집 범주는 다음 행동 후보에서 제거합니다.

## 실험 결과

### 조직 조건 비교

3조건 × 4시드, 총 12회입니다. 토큰은 입력과 출력 토큰의 합입니다.

| 조건 | 실행 수 | 평균 행동 수 | 평균 토큰 | 평균 시간 초 | 유효 게임 |
|---|---:|---:|---:|---:|---:|
| 단독 | 4 | 5.0 | 9,747 | 29.10 | 4/4 |
| 고정 역할 | 4 | 5.5 | 9,876 | 28.18 | 4/4 |
| 자유 조직 | 4 | 5.0 | 9,823 | 28.76 | 4/4 |

![조직 조건 비교](analysis/final_results/organization_comparison.png)

세 조건의 완성률은 모두 100%였습니다. 이 결과만으로 자유 조직이 더 좋은 게임을 만들거나 항상 더 효율적이라고 결론 내릴 수는 없습니다. 확인한 것은 역할을 정하지 않은 조건도 작은 과제를 비슷한 비용으로 완성할 수 있었다는 점입니다.

### 공유 상태 가시성 비교

자유 조직에서 공동 상태의 최신성이 중복 행동에 영향을 주는지 확인했습니다.

| 공유 상태 | 실행 수 | 평균 행동 수 | 평균 토큰 | 평균 시간 초 | 유효 게임 |
|---|---:|---:|---:|---:|---:|
| 즉시 갱신 | 4 | 5.0 | 9,805 | 30.32 | 4/4 |
| 라운드 지연 | 4 | 9.0 | 17,797 | 50.87 | 4/4 |

![공유 상태 가시성 비교](analysis/final_results/shared_visibility_ablation.png)

상태 갱신을 늦추면 두 에이전트가 같은 미완성 필드를 선택하는 중복 편집이 발생했습니다. 그 결과 행동 수는 80.0%, 토큰은 약 81.5%, 시간은 약 67.8% 증가했습니다. 본 과제에서 관찰한 최소 협업 장치는 많은 대화보다 **서로의 작업이 즉시 기록되고 다음 행동에 반영되는 공동 작업공간**에 가까웠습니다.

## 대표 실행과 오프라인 데모

[통합 데모](demo/Agent_Arena_Integrated_Demo.html)는 별도 서버, 인터넷, GPU 없이 브라우저에서 실행됩니다.

데모에서 확인할 수 있는 내용은 다음과 같습니다.

1. 실제 생성된 `Team Escape Room` 플레이
2. 자유 조직 조건 첫 3라운드의 에이전트별 편집 순서
3. 실험자가 고정한 게임 골격과 LLM이 생성한 내용의 구분

![자유 조직 편집 추적](demo/Agent_Arena_Integrated_Demo_trace.png)

## 구현 과정에서 보완한 부분

| 초기 문제 | 최종 구현 |
|---|---|
| 큰 게임 JSON을 한 번에 생성하면서 출력 잘림과 필드 누락 발생 | 한 호출에 하나의 작은 편집만 허용 |
| 모델이 tool marker 없이 JSON을 출력하거나 예상하지 않은 호출 생성 | Qwen tool-call 파서와 허용 도구 검증 추가 |
| 한 에이전트의 형식 오류가 전체 실행을 중단 | 잘못된 행동만 기록하고 다음 에이전트 실행 계속 |
| 완성된 필드를 다시 생성하는 중복 행동 | 완료된 편집 범주의 도구를 후보에서 제거 |
| 정적 결과 화면만으로는 생성 결과의 실행 가능성을 확인하기 어려움 | 저장된 실제 결과를 재생하는 오프라인 통합 데모 제작 |
| 제작자 한 명의 콘텐츠 평가가 객관적 근거가 되기 어려움 | 주관적 품질 점수는 정식 결과에서 제외하고 구조·행동·토큰·시간을 보고 |

이 수정 과정은 단순히 프롬프트를 길게 만드는 대신, LLM 출력의 불확실성을 작은 도구와 결정론적 검증으로 제한하는 방향으로 진행했습니다.

## 모델과 실행 환경

- 모델: `Qwen/Qwen2.5-7B-Instruct`
- 양자화: bitsandbytes NF4 4bit
- 연산 dtype: BF16
- 디코딩: greedy decoding
- 최대 입력 토큰: 4,096
- 대표 최대 출력 토큰: 700
- 서버: NVIDIA A100 80GB PCIe의 MIG 1g.10gb
- Python 3.10.14, Transformers 4.57.6

파인튜닝은 수행하지 않았습니다. 독립변인은 모델 가중치가 아니라 조직 조건과 공유 상태 가시성이므로, 모든 조건에 같은 모델을 사용했습니다.

## 설치와 테스트

로컬 단위 테스트와 오프라인 데모에는 GPU가 필요하지 않습니다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe reproduce.py
```

`reproduce.py`는 선별 테스트를 실행하고, 대표 게임을 validator로 검사한 뒤, `evidence/results/`의 원본 JSON에서 최종 표와 그림을 다시 생성합니다. 성공하면 마지막에 `REPRODUCTION_PASS`가 표시됩니다. 전체 개발 코드의 93개 테스트와 clean 제출본의 핵심 경로 54개 테스트를 통과했습니다.

자세한 Windows, Linux 실행 순서와 재현 범위는 [재현 안내](docs/REPRODUCIBILITY.md)에 정리했습니다.

## GPU 실험 재현

서버 의존성을 설치합니다.

```bash
python -m pip install -r requirements_server.txt
```

대표 자유 조직 실행:

```bash
python run_game_jam_granular_pilot.py \
  --model Qwen/Qwen2.5-7B-Instruct \
  --device auto --dtype bfloat16 --quantization 4bit \
  --rounds 10 --seed 20261129 \
  --max-input-tokens 4096 --max-output-tokens 700 \
  --output granular_free_pilot.json \
  --trace granular_free_pilot.jsonl
```

세 조직 조건 비교:

```bash
python run_game_jam_comparison.py \
  --model Qwen/Qwen2.5-7B-Instruct \
  --device auto --dtype bfloat16 --quantization 4bit \
  --max-input-tokens 4096 --max-output-tokens 700 \
  --max-activations 6 \
  --seeds 20261129 20261130 20261201 20261202 \
  --output organization_comparison.json
```

공유 상태 가시성 비교:

```bash
python run_shared_visibility_ablation.py \
  --model Qwen/Qwen2.5-7B-Instruct \
  --device auto --dtype bfloat16 --quantization 4bit \
  --max-input-tokens 4096 --max-output-tokens 700 \
  --max-activations 9 \
  --seeds 20261203 20261204 \
  --output shared_visibility_ablation.json
```

## 저장소 구조

```text
├─ arena/                    # 로컬 모델 provider
├─ game_jam/                 # 게임 상태, 편집 도구, validator, Qwen adapter
├─ tests/                    # 단위·프로토콜 테스트
├─ analysis/final_results/   # 원본 결과에서 다시 계산한 표와 그래프
├─ demo/                     # 실행 가능한 오프라인 통합 데모
├─ evidence/                 # 선별한 원본 실행 결과와 서버 환경 기록
├─ evaluation/               # 독립 평가자가 있을 때 사용할 보조 평가 도구
├─ presentation/             # 최종 발표자료 PPTX와 PDF
├─ report/                   # 최종 보고서 DOCX와 PDF
├─ scripts/                  # 실험 집계, 보고서와 제출본 생성 도구
├─ run_game_jam_granular_pilot.py
├─ run_game_jam_comparison.py
└─ run_shared_visibility_ablation.py
```

## 결과 해석의 범위

- 한 개의 7B 모델과 두 에이전트만 사용했습니다.
- 두 장면과 두 엔딩으로 구성된 작은 과제입니다.
- 대표 실행에서는 직접 메시지, 도움 요청, 비공개 정보 공유가 발생하지 않았습니다.
- greedy decoding을 사용해 동일 prompt의 생성 다양성이 작습니다.
- 독립된 사람 평가가 없어 게임 내용 품질의 우열은 주장하지 않습니다.
- 자유 조직의 일반적 우월성이 아니라 작은 과제에서의 실행 가능성과 공동 상태 최신성의 영향을 확인했습니다.

## 문서와 근거

- [최종 발표자료 PDF](presentation/LLM_Project_20221275_이민성.pdf)
- [최종 발표자료 PPTX](presentation/LLM_Project_20221275_이민성.pptx)
- [최종 보고서 PDF](report/AgentArena_최종보고서_20221275_이민성.pdf)
- [최종 보고서 DOCX](report/AgentArena_최종보고서_20221275_이민성.docx)
- [최종 실험 자동 집계](analysis/final_results/FINAL_RESULTS.md)
- [재현 안내](docs/REPRODUCIBILITY.md)
- [관련 연구와 프로젝트 위치](docs/RELATED_WORKS_POSITIONING.md)
- [실험 재현 범위](docs/FINAL_SUBMISSION_SCOPE.md)
