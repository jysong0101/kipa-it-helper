# 인터넷이 막힌 내부 PC에 설치하기 (Ollama + bge-m3 임베딩)

인터넷이 되는 PC에서 필요한 파일을 모두 받아 옮긴 뒤, 내부 PC에서 아래 순서대로 실행한다.
생성 모델은 아직 mock이다. 이 문서는 **사례 벡터화와 검색까지** 다룬다.

2026-12-07 Windows 11 PC에서 아래 구성으로 끝까지 실행해 확인했다(인터넷이 되는 PC에서 확인했고, 실제 내부 PC에서는 아직 확인하지 않았다).
Python 3.12.5, openpyxl 3.1.5, Ollama 0.40.21, bge-m3(F16, 1024차원, 약 1.2GB).

## 1. 인터넷이 되는 PC에서 준비할 것

| 무엇 | 받는 방법 | 크기 |
|---|---|---|
| 이 저장소 | `git clone https://github.com/jysong0101/kipa-it-helper` 또는 GitHub에서 ZIP 다운로드 | 작음 |
| Python 3.11 이상 설치 파일 | python.org에서 Windows installer (64-bit) | 약 25MB |
| openpyxl 패키지 파일 | 저장소 폴더에서 `py -3 -m pip download -r requirements.txt -d wheels` | 1MB 미만 |
| Ollama 설치 파일 | github.com/ollama/ollama/releases 에서 `OllamaSetup.exe` (버전별로 크기가 다름, 수백 MB 이상) | 큼 |
| bge-m3 모델 파일 | Ollama 설치 후 `ollama pull bge-m3` → `%USERPROFILE%\.ollama\models` 폴더 통째로 | 약 1.2GB |
| 사례 엑셀 | 사내에서 받은 최종본 (저장소에 없음) | 작음 |

- `wheels` 폴더는 내부 PC와 **같은 Python 버전**으로 받아야 한다(예: 둘 다 3.12).
- 모델 폴더(`models`) 안에는 `blobs`와 `manifests`가 있다. 둘 다 옮긴다.

## 2. 내부 PC에서 설치

PowerShell에서 실행한다. 저장소는 `C:\kipa-it-helper`처럼 영문 경로에 둔다.

```powershell
# (1) Python 설치 후 확인
py -3 --version

# (2) 가상환경과 패키지 (인터넷 없이)
cd C:\kipa-it-helper
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install --no-index --find-links wheels -r requirements.txt

# (3) Ollama 설치: OllamaSetup.exe 실행
# (4) 모델 파일: 옮겨 온 models 폴더를 %USERPROFILE%\.ollama\models 에 그대로 넣는다
ollama list          # bge-m3 가 보이면 됨

# (5) 사례 엑셀과 설정
copy <옮겨 온 엑셀> data\raw\cases.xlsx
copy config\settings.ollama.example.toml config\settings.toml
```

## 3. 실행 확인

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests   # 테스트 (모델 불필요)
.venv\Scripts\python.exe scripts\convert.py               # 엑셀 → data\cases.jsonl
.venv\Scripts\python.exe scripts\build_index.py           # 사례 벡터화 → data\index\A.json, B.json
.venv\Scripts\python.exe scripts\evaluate.py              # 평가 질문 세트로 검색 순위 확인
.venv\Scripts\python.exe -m app.server                    # http://127.0.0.1:8000
```

- `build_index.py`가 `검색안 A: 24건, openai_compat:bge-m3, …초`처럼 끝나면 벡터화가 된 것이다.
- `evaluate.py` 결과는 이 PC에서 확인한 값(A·B 모두 통과 14, 실패 1)과 비교한다. 엑셀 최종본이면 달라질 수 있다.
- 서버를 띄운 뒤 `http://127.0.0.1:8000/api/health`의 `"embedding"`이 `openai_compat:bge-m3`이면 실제 임베딩을 쓰고 있다.

## 4. 엑셀이 바뀌었을 때

```powershell
.venv\Scripts\python.exe scripts\convert.py
.venv\Scripts\python.exe scripts\build_index.py
```

그다음 서버를 다시 띄운다. 인덱스를 다시 만들지 않아도 서버가 바뀐 데이터를 감지해 메모리에서 새로 만들지만, 미리 만들어 두는 편이 시작이 빠르다.

## 5. 알아 둘 점

- **주소는 `127.0.0.1`을 쓴다.** Windows에서 `localhost`로 부르면 요청마다 약 2초가 더 걸렸다.
- **첫 요청이 느리다.** Ollama는 모델을 처음 불러올 때 30초 가까이 걸릴 수 있고, 한동안 안 쓰면(기본 5분) 메모리에서 내린다. 그래서 설정의 임베딩 제한 시간은 120초다. 계속 올려 두려면 Ollama를 실행하기 전에 사용자 환경 변수 `OLLAMA_KEEP_ALIVE`를 `-1`로 둔다.
- 모델이 올라간 뒤에는 질문 1건 임베딩이 0.1초 이내, 사례 24건 전체 벡터화가 1초 이내였다(CPU 기준).
- 임베딩 모델을 바꾸면 인덱스를 다시 만들고, `min_score` 같은 기준값을 평가 질문 세트로 다시 맞춘다.
- 다른 PC에서 접속하게 하려면 설정의 `[server] host`를 `0.0.0.0`으로 바꾸고 방화벽에서 포트를 연다. Ollama는 그대로 `127.0.0.1`에 둔다.
