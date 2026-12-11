# 최종 코드 검증 기록

검증일: 2026년 12월 5일

## 1. 개발 폴더 테스트

프로젝트의 기존 가상환경에서 실행했다.

```powershell
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

결과: **93개 테스트 통과**

처음 시스템 Python 3.11로 실행했을 때 `pydantic`이 없어 10개 테스트 모듈을 불러오지 못했다. 이는 코드 오류가 아니라 잘못된 Python 환경 선택 문제였으며, 프로젝트 가상환경을 사용해 전체 통과를 확인했다.

## 2. clean 제출본 독립 검증

초기 staging, 중간 runner, 배포 ZIP을 제외한 clean 패키지를 별도 폴더에 만든 뒤 그 폴더를 작업 디렉터리로 사용했다.

```powershell
..\..\..\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

결과: **최종 실행 경로와 연결된 선별 테스트 54개 통과**

검증 범위:

- 세분화 도구와 starter game
- 게임 validator
- 자유 조직 granular runner
- 단독·고정 역할·자유 조직 비교 설정
- 공유 작업환경 action guard와 collaboration gate
- Qwen tool template 및 protocol
- 블라인드 품질 평가 집계

## 3. 데모와 평가 화면

- 통합 데모 HTML의 JavaScript 문법 검사 통과
- Chrome headless에서 플레이, 생성 과정, 고정 틀 화면 렌더링 확인
- 블라인드 평가 HTML의 JavaScript 문법 검사와 Chrome headless 렌더링 확인
- 조직 비교 12회에서 SHA-256 기준 고유 게임 8개 추출 확인

## 4. 파일 무결성

clean 제출 폴더의 모든 파일에 대해 `MANIFEST_SHA256.txt`를 생성하고 다시 계산한 값과 일치하는지 확인했다.

결과: **MANIFEST_OK**

최종 ZIP 옆에는 archive 자체의 SHA-256을 기록한 `.sha256` 파일도 생성한다.

## 5. 민감정보 검사

다음 범주의 문자열을 clean 제출 폴더에서 파일 내용 기준으로 검사했다.

- 개인 이메일과 기존 초대 계정 문자열
- 과거 임시 비밀번호 문자열
- OpenAI 형식의 장문 API key
- RSA/OpenSSH private key header
- 값이 직접 할당된 장문 API key 패턴

결과: **SENSITIVE_SCAN_CLEAR**

## 6. 남은 외부 작업

코드 검증과 패키징은 완료했다. 사람의 판단이 필요한 다음 항목은 별도다.

1. 최종 보고서 형식과 페이지 구성 확정
2. 자동 집계 표·그래프와 보고서 수치 대조
3. 최종 제출 패키지 재생성
4. GitHub 저장소 생성 또는 기존 계정에 업로드

블라인드 평가 도구는 구현했지만 제작자 단독 자기평가는 정식 결과에서 제외했다. 독립 평가자가 없는 상황에서 주관적 점수를 추가하는 것보다 재현 가능한 구조·비용 지표만 보고하는 편이 타당하다고 판단했다.
