# 내부 PC에 설치하기 (Ollama + bge-m3 임베딩)

내부 PC에 인터넷과 Claude Code가 있다는 전제다. 생성 모델은 아직 mock이고, 이 문서는 **사례 벡터화·검색·웹 화면**까지 다룬다.
인터넷이 막힌 경우는 맨 아래 [부록](#부록-인터넷이-막힌-pc)을 본다.

## 1. 설치와 확인 (명령 하나)

준비: Python 3.11 이상(python.org, 설치 시 'Add python.exe to PATH' 체크), git, 사례 엑셀.

```powershell
git clone https://github.com/jysong0101/kipa-it-helper C:\kipa-it-helper
cd C:\kipa-it-helper
# 사례 엑셀을 data\raw\cases.xlsx 로 복사한다 (저장소에는 올라가지 않는다)
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -InstallOllama
```

`scripts\setup.ps1`이 순서대로 하는 일(여러 번 돌려도 된다):

1. Python 버전 확인 → `.venv` 생성 → `requirements.txt` 설치
2. `config\settings.toml`이 없으면 `settings.ollama.example.toml`을 복사(있으면 그대로 둠)
3. 테스트 → Ollama 확인(없으면 `-InstallOllama`일 때 winget 설치) → 임베딩 모델이 없으면 `ollama pull`
4. 엑셀 변환 → 벡터화(인덱스) → 평가 → 웹 서버를 잠깐 띄워 `/api/health` 확인
5. 단계별 통과/실패 요약. 실패하면 그 단계에서 멈추고 해결 방법을 출력한다

옵션: `-Mock`(실제 모델 없이 확인), `-SkipEval`(평가 생략).

2026-12-08 저장소 파일만 새 폴더에 복사해 Windows PowerShell 5.1로 실행, 전 단계 통과 확인(Ollama는 이미 설치된 PC라 `-InstallOllama` 설치 경로는 미확인).
평가 결과는 `PROGRESS.md`의 bge-m3 표와 비교한다. 엑셀 최종본이면 달라질 수 있다.

## 2. 서버 실행

```powershell
.venv\Scripts\python.exe -m app.server     # http://127.0.0.1:8000
```

서버는 시작할 때 임베딩 모델을 미리 불러 둔다(`임베딩 모델 준비 완료 (n초)`). 그래서 첫 직원 질문이 모델 로드를 기다리지 않는다.

## 3. 운영 전 체크리스트

- [ ] **서비스 대상 사례**: `config\settings.toml`의 `[data] include_statuses`를 `["검증 완료"]`로 바꾼다. 지금 기본값은 `검증 대기`도 포함한다(시제품용). 바꾼 뒤 `convert.py` → `build_index.py`.
- [ ] **다른 PC에서 접속**: `[server] host = "0.0.0.0"`으로 바꾸고, 관리자 PowerShell에서 포트를 연다. Ollama는 그대로 `127.0.0.1`에 둔다.
  ```powershell
  New-NetFirewallRule -DisplayName "kipa-it-helper" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow
  ```
- [ ] **모델 상주**: Ollama는 한동안(기본 5분) 안 쓰면 모델을 메모리에서 내린다. 계속 올려 두려면 사용자 환경 변수 `OLLAMA_KEEP_ALIVE`를 `-1`로 두고 Ollama를 다시 시작한다.
  ```powershell
  [Environment]::SetEnvironmentVariable("OLLAMA_KEEP_ALIVE", "-1", "User")
  ```
- [ ] **관리자 화면**: 환경 변수 `KIPA_ADMIN_TOKEN`을 정해 두면 `/?admin`에서 모델 선택·검색 점수를 볼 수 있다. 정하지 않으면 꺼져 있다.
- [ ] **로그**: `logs\queries.jsonl`에 직원 질문이 그대로 쌓인다. 보관 기간과 열람 범위를 정한다.

## 4. 엑셀이 바뀌었을 때

```powershell
.venv\Scripts\python.exe scripts\convert.py
.venv\Scripts\python.exe scripts\build_index.py
```

그다음 서버를 다시 띄운다. 인덱스를 다시 만들지 않아도 서버가 바뀐 데이터를 감지해 메모리에서 새로 만들지만, 미리 만들어 두는 편이 시작이 빠르다.

## 5. 알아 둘 점

- **주소는 `127.0.0.1`을 쓴다.** Windows에서 `localhost`로 부르면 요청마다 약 2초가 더 걸렸다.
- **모델 첫 로드가 느릴 수 있다.** 처음 받은 직후 약 28초가 걸린 적이 있어 임베딩 제한 시간은 120초다. 이후 재로드는 약 3초였다.
- 모델이 올라간 뒤에는 질문 1건 임베딩이 0.1초 이내, 사례 24건 전체 벡터화가 1초 이내였다(CPU 기준).
- 임베딩 모델을 바꾸면 인덱스를 다시 만들고, `min_score` 같은 기준값을 평가 질문 세트로 다시 맞춘다.
- 확인한 구성: Python 3.12.5, openpyxl 3.1.5, Ollama 0.40.21, bge-m3(F16, 1024차원, 약 1.2GB).

## 부록: 인터넷이 막힌 PC

인터넷이 되는 PC에서 아래를 받아 옮긴 뒤 `setup.ps1`을 돌린다(설치 단계에서 인터넷을 찾으면 그 단계만 수동으로 한다).

| 무엇 | 받는 방법 |
|---|---|
| 이 저장소 | GitHub에서 ZIP 다운로드 |
| Python 설치 파일 | python.org Windows installer (64-bit) |
| openpyxl 패키지 파일 | `py -3 -m pip download -r requirements.txt -d wheels` (내부 PC와 같은 Python 버전으로) |
| Ollama 설치 파일 | github.com/ollama/ollama/releases 의 `OllamaSetup.exe` |
| bge-m3 모델 | `ollama pull bge-m3` 후 `%USERPROFILE%\.ollama\models` 폴더 통째로(`blobs`, `manifests` 둘 다) |

```powershell
.venv\Scripts\python.exe -m pip install --no-index --find-links wheels -r requirements.txt
```
