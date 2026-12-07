# Claude Code 시작 프롬프트

## A. 처음 설치할 때 (새 PC·서버)

준비: 사례 엑셀(`cases.xlsx`)과 내부 메모(`internal-notes.md`)를 `다운로드` 폴더에 받아 둔다.
VS Code에서 저장소를 받을 **상위 폴더**(예: `C:\Users\<이름>\source`)를 열고 Claude Code에 붙여 넣는다.

```
사내 전산 자가조치 챗봇 시제품을 이 PC에 설치하고 실행 확인까지 해라. 이전에는 웹 채팅에서 작업했고, 이제 Claude Code에서 이어서 개발한다.

1. 저장소 받기
- 현재 폴더에 https://github.com/jysong0101/kipa-it-helper 를 clone한다. 같은 이름 폴더가 이미 있으면 덮어쓰지 말고 git pull만 한다.

2. 저장소에 없는 파일 배치 (공개 저장소라 일부러 뺀 파일)
- 다운로드 폴더에서 cases.xlsx를 찾아 kipa-it-helper/data/raw/cases.xlsx로 복사한다.
- 다운로드 폴더에서 internal-notes.md를 찾아 kipa-it-helper/docs/internal-notes.md로 복사한다.
- 파일 이름이 'cases (1).xlsx'처럼 바뀌었을 수 있으니 비슷한 이름도 찾아본다. 못 찾으면 멈추고 경로를 물어봐라.
- git status로 두 파일이 커밋 대상에 나오지 않는지(.gitignore로 제외되는지) 확인한다.

3. 맥락 파악
- CLAUDE.md, PROGRESS.md, README.md, docs/internal-notes.md를 읽는다.
- internal-notes.md는 웹 채팅 시기의 전체 메모다. 현황은 PROGRESS.md가 기준이다.

4. 실행 확인 (README "빠른 실행" 기준)
- Python 3.11 이상인지 확인한다. 없거나 낮으면 멈추고 알려라.
- 가상환경(.venv)을 만들고 requirements.txt를 설치한다.
- 테스트: python -m unittest discover -s tests
- 엑셀 변환: python scripts/convert.py
- 평가: python scripts/evaluate.py
- 서버를 띄워 /api/health가 응답하는지만 확인하고 종료한다.

5. 보고
- 결론부터, 짧게.
- 현재 상태를 완료(실제로 실행해 확인한 것), 정한 방향, 미결정으로 나눠라.
- 실행 결과가 PROGRESS.md와 다르면 짚어라.
- 다음에 할 작업 2~3개를 제안해라.
- 마지막으로, 앞으로는 VS Code에서 kipa-it-helper 폴더 자체를 열어야 CLAUDE.md가 자동으로 읽힌다고 알려라.

작업 규칙
- 저장소는 공개 상태다. 엑셀, data/ 산출물, logs/, docs/internal-notes.md, 서버 이름, 내부 주소, API 키는 커밋하지 않는다. 커밋 전에 커밋 대상 목록을 보여 줘라.
- 실행하고 확인한 것만 완료로 기록한다. mock 평가 결과는 실제 검색 정확도가 아니다.
- 단순한 구현을 우선한다. 외부 패키지를 새로 추가해야 하면 먼저 물어봐라. 지금은 openpyxl만 쓴다.
- 작업이 끝나면 PROGRESS.md를 갱신한다.
- 답변은 한국어로 한다.
```

## B. 이미 설치된 PC에서 이어서 작업할 때

VS Code에서 `kipa-it-helper` 폴더를 열고 붙여 넣는다.

```
git pull로 최신 상태를 받고, PROGRESS.md와 최근 커밋을 보고 현재 상태와 다음 할 일을 짧게 요약해라.
```

## 저장소에 없는 파일

| 파일 | 위치 | 비고 |
|---|---|---|
| 사례 엑셀 | `data/raw/cases.xlsx` | `.gitignore`로 제외 |
| 내부 메모 | `docs/internal-notes.md` | 서버 정보·사례별 지침. `.gitignore`로 제외 |
