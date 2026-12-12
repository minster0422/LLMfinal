# 재현 안내

이 저장소는 재현을 두 단계로 나눈다.

## 1. 제출 결과 검증과 재집계

GPU와 모델 다운로드 없이 실행할 수 있다. 저장된 원본 실험 JSON에서 최종 표와 그림을 다시 만들고, 대표 게임의 구조와 핵심 코드 테스트를 함께 확인한다.

```bash
python -m venv .venv
```

Windows:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe reproduce.py
```

Linux 또는 macOS:

```bash
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python reproduce.py
```

성공하면 마지막에 `REPRODUCTION_PASS`가 출력된다. 다시 생성되는 파일은 다음과 같다.

- `analysis/final_results/organization_summary.csv`
- `analysis/final_results/shared_visibility_summary.csv`
- `analysis/final_results/organization_comparison.png`
- `analysis/final_results/shared_visibility_ablation.png`
- `analysis/final_results/FINAL_RESULTS.md`

## 2. LLM 추론 전체 재실행

전체 재실행에는 CUDA GPU와 약 10GB 이상의 사용 가능한 VRAM을 권장한다. 최초 실행에서는 Hugging Face에서 `Qwen/Qwen2.5-7B-Instruct` 가중치를 받으므로 인터넷 연결과 저장 공간도 필요하다.

```bash
python -m pip install -r requirements_server.txt
```

조직 조건 비교:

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

GPU 종류와 소프트웨어 버전에 따라 실행 시간은 달라질 수 있다. greedy decoding을 사용하지만 GPU 연산과 라이브러리 구현 차이 때문에 생성 문장이 바이트 단위로 완전히 같다고 보장하지는 않는다. 대신 모든 결과는 같은 JSON 스키마와 게임 구조 validator를 통과해야 한다.

## 포함된 데이터

`evidence/results/`에는 보고서 수치를 다시 계산하는 데 필요한 원본 실행 JSON을 넣었다. 모델 가중치와 Hugging Face 캐시는 라이선스와 용량 문제로 포함하지 않았다.
