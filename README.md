# kipa-it-helper

사내 전산 문제(VDI, 메신저, 그룹웨어, 프린터, Windows 설정 등)를 직원이 증상으로 질문하면, 기존 조치 사례를 검색해 직접 따라 할 수 있게 안내하는 자가조치 챗봇 시제품이다.

- 지금은 **mock 모드**로 전체 흐름이 돈다. 실제 임베딩·생성 모델은 설정만 바꿔 나중에 연결한다.
- 외부 패키지는 `openpyxl` 하나뿐이다. 웹 서버와 모델 호출은 Python 표준 라이브러리로 동작한다(내부망 반입이 쉽다).
- 진행 상황은 `PROGRESS.md`, 프로젝트 맥락은 `CLAUDE.md`를 본다.

## 새 PC 설치 (명령 하나, 권장)

사례 엑셀을 `data\raw\cases.xlsx`로 복사한 뒤 저장소 폴더에서 실행한다. 설치부터 벡터화·평가·서버 확인까지 단계별로 통과/실패를 보여 준다. 자세한 내용과 운영 전 체크리스트는 [docs/INSTALL-internal.md](docs/INSTALL-internal.md).

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -InstallOllama
```

## 빠른 실행 (mock)

준비물: Python 3.11 이상, 사례 엑셀(`조치사항 입력` 시트가 있는 파일).

**Windows (PowerShell)**

```powershell
git clone https://github.com/jysong0101/kipa-it-helper
cd kipa-it-helper
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

# 사례 엑셀을 data\raw\cases.xlsx 로 복사한다 (저장소에는 올라가지 않는다)
.venv\Scripts\python.exe scripts\convert.py
.venv\Scripts\python.exe -m app.server
```

**Mac / Linux**

```bash
git clone https://github.com/jysong0101/kipa-it-helper && cd kipa-it-helper
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
# 사례 엑셀을 data/raw/cases.xlsx 로 복사
.venv/bin/python scripts/convert.py
.venv/bin/python -m app.server
```

브라우저에서 http://localhost:8000 을 연다.

## 명령 모음

| 명령 | 하는 일 |
|---|---|
| `python scripts/convert.py` | 엑셀 → `data/cases.jsonl` 변환과 자동 검사(ID 중복, 필수 칸, 검증 상태 값, 편집 메모, 번호 형식). 오류가 있으면 멈춘다 |
| `python scripts/build_index.py` | 검색안(A/B)별 인덱스를 `data/index/`에 만든다. mock에서는 생략해도 서버가 알아서 만든다 |
| `python scripts/evaluate.py` | `eval/questions.json`을 A/B안으로 돌려 정답 순위와 분기를 `data/eval/*.csv`로 저장 |
| `python -m app.server` | 웹 서버 실행 |
| `python -m unittest discover -s tests` | 테스트(가짜 사례로 동작) |

## 관리자 화면 (모델 선택·검색 점수 보기)

환경 변수 `KIPA_ADMIN_TOKEN`을 정하고 서버를 띄운 뒤, `http://localhost:8000/?admin` 에서 토큰을 입력한다.

```powershell
$env:KIPA_ADMIN_TOKEN = "원하는-값"; .venv\Scripts\python.exe -m app.server
```

일반 직원 화면에는 모델 선택과 점수가 보이지 않는다.

## 검색 과정 시연 화면

대화창 없이, 질문 하나가 사례 점수 → 기준선·'비슷함' 구간 → 답변/확인 질문/근거 부족으로 나뉘는 과정을 한 화면에 보여 준다. 생성 모델과 로그는 쓰지 않는다. 기준값 슬라이더로 판정이 어떻게 바뀌는지 볼 수 있다(화면에서만, 서버 설정은 그대로). 점수가 보이므로 `--demo`를 줄 때만 켜진다.

```powershell
.venv\Scripts\python.exe -m app.server --demo     # http://127.0.0.1:8000/demo
```

## 실제 모델 연결

**임베딩 (Ollama + bge-m3, 확인됨)**: `scripts\setup.ps1`이 아래를 자동으로 한다. 직접 하려면 Ollama를 설치하고 `ollama pull bge-m3`를 한 뒤 설정을 복사한다. 인터넷이 막힌 PC는 [docs/INSTALL-internal.md](docs/INSTALL-internal.md) 부록을 본다.

```powershell
copy config\settings.ollama.example.toml config\settings.toml
.venv\Scripts\python.exe scripts\build_index.py
.venv\Scripts\python.exe scripts\evaluate.py
```

**직접 설정할 때**

1. `config/settings.example.toml`을 `config/settings.toml`로 복사한다(저장소 제외 파일).
2. `[embedding]`의 `provider = "openai_compat"`, `model`, `base_url`을 채운다. 모델이 질의·문서 접두어를 요구하면 `query_prefix`, `doc_prefix`도 채운다.
3. `[generation.profiles.*]`의 `model`을 채우고 `default`·`enabled`를 고른다.
4. API 키는 파일에 쓰지 않고 환경 변수로 둔다(예: `OPENAI_API_KEY`).
5. `python scripts/build_index.py` → `python scripts/evaluate.py --with-answer`로 확인한다.

OpenAI API와, 같은 형식을 제공하는 로컬 서버(Ollama, vLLM 등)는 `base_url`만 바꿔 같은 코드로 쓴다. 임베딩 모델을 바꾸면 인덱스를 다시 만들어야 한다(서버는 맞지 않는 인덱스를 감지해 메모리에서 다시 만든다).

## 인터넷이 막힌 서버에 설치할 때

외부 PC에서 패키지 파일을 받아 함께 옮긴다.

```powershell
# 외부 PC
pip download -r requirements.txt -d wheels
# 서버
py -3 -m pip install --no-index --find-links wheels -r requirements.txt
```

## 구조

```
app/         서버와 핵심 로직
  cases.py     엑셀 읽기·검사·JSONL
  search.py    검색용 문장(A/B), 벡터 인덱스, 키워드 일치
  models.py    임베딩·생성 모델 호출(mock / OpenAI 호환)
  answer.py    답변·확인 질문·근거 부족 분기
  service.py   질문 처리, 대화 상태, 로그
  server.py    웹 서버(API + 화면)
  static/      웹 화면
config/      설정 예시, 프롬프트
eval/        평가 질문 세트
scripts/     변환·인덱스·평가 스크립트
tests/       테스트
data/        엑셀·변환 결과·인덱스·평가 결과 (저장소 제외)
logs/        질문·피드백 로그 (저장소 제외)
```

## 답변 방식

- `verbatim`(기본): 조치 절차는 엑셀 원문 그대로 보여 주고, 모델은 위에 붙는 안내 문장만 쓴다. 명령어·입력값이 바뀔 위험이 없다.
- `generate`: 모델이 사례를 바탕으로 답변 전체를 쓰고, 원문은 접어서 함께 보여 준다.
- 모델 호출이 실패하면 기본 안내 문장과 원문 절차로 대체한다.
