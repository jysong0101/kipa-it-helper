"""엑셀 사례 읽기, 검사, JSONL 입출력."""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

# 코드에서 쓰는 키 → 엑셀 열 이름. 열 순서가 바뀌어도 이름으로 찾는다.
COLUMNS = {
    "id": "사례 ID",
    "category": "분류",
    "title": "제목",
    "symptom": "증상",
    "keywords": "검색어·오류코드",
    "condition": "적용 조건",
    "check": "확인 방법",
    "action": "직원 조치",
    "escalation": "담당자 이관 조건",
    "success": "성공 기준",
    "source": "원본 문서",
    "verified_at": "마지막 확인일",
    "status": "검증 상태",
}
REQUIRED_FIELDS = ["id", "title", "symptom", "action", "success", "status"]
STATUSES = ("검증 대기", "검증 완료", "사용 중지")
ID_PATTERN = re.compile(r"^IT-\d{3,}$")
NOTE_PATTERN = re.compile(r"원문에")
NOTE_FIELDS = ["symptom", "keywords", "condition", "check", "action", "escalation", "success"]


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, dt.datetime):
        return value.date().isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    return str(value).strip()


def read_excel(path: str | Path, sheet: str) -> list[dict]:
    import openpyxl

    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"엑셀 파일이 없습니다: {path}")
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        if sheet not in wb.sheetnames:
            raise ValueError(f"시트 '{sheet}'가 없습니다. 있는 시트: {wb.sheetnames}")
        rows = wb[sheet].iter_rows(values_only=True)
        header = [_cell(c) for c in next(rows, [])]
        missing = [col for col in COLUMNS.values() if col not in header]
        if missing:
            raise ValueError(f"필수 열이 없습니다: {missing}")
        pos = {key: header.index(col) for key, col in COLUMNS.items()}
        cases = []
        for row_no, row in enumerate(rows, start=2):
            values = [_cell(c) for c in row]
            if not any(values):
                continue
            case = {key: (values[i] if i < len(values) else "") for key, i in pos.items()}
            case["source_row"] = row_no
            cases.append(case)
        return cases
    finally:
        wb.close()


def validate(cases: list[dict]) -> list[dict]:
    """사람이 엑셀을 고치며 생기기 쉬운 실수를 찾는다. error는 변환을 멈추고 warning은 알리기만 한다."""
    issues: list[dict] = []

    def add(level: str, case: dict, field: str, message: str) -> None:
        issues.append({
            "level": level,
            "id": case.get("id") or f"{case.get('source_row')}행",
            "column": COLUMNS.get(field, field),
            "message": message,
        })

    seen: dict[str, int] = {}
    for c in cases:
        cid = c.get("id", "")
        if cid and not ID_PATTERN.match(cid):
            add("error", c, "id", "사례 ID가 IT-001 형식이 아닙니다.")
        elif cid in seen:
            add("error", c, "id", f"{seen[cid]}행과 사례 ID가 중복됩니다.")
        elif cid:
            seen[cid] = c.get("source_row", 0)

        for f in REQUIRED_FIELDS:
            if not c.get(f):
                add("error", c, f, "필수 칸이 비어 있습니다.")

        status = c.get("status", "")
        if status and status not in STATUSES:
            add("error", c, "status", f"검증 상태는 {', '.join(STATUSES)} 중 하나여야 합니다.")
        if status == "검증 완료" and not c.get("verified_at"):
            add("warning", c, "verified_at", "검증 완료인데 마지막 확인일이 비어 있습니다.")

        for f in NOTE_FIELDS:
            if NOTE_PATTERN.search(c.get(f, "")):
                add("warning", c, f, "편집 메모로 보이는 문구('원문에…')가 있습니다. 검색과 답변에 그대로 쓰입니다.")

        action = c.get("action", "").strip()
        lines = [l for l in action.splitlines() if l.strip()]
        if action and not re.match(r"^\s*1\.", action) and (len(lines) > 1 or action.count(". ") >= 2):
            add("warning", c, "action", "직원 조치가 '1.'로 시작하는 번호 목록 형식이 아닙니다.")
    return issues


def write_jsonl(path: str | Path, cases: list[dict]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for c in cases:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")


def read_jsonl(path: str | Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def filter_by_status(cases: list[dict], include: list[str]) -> list[dict]:
    allowed = set(include) - {"사용 중지"}
    return [c for c in cases if c.get("status") in allowed]
