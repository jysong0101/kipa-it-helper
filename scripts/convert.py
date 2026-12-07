"""엑셀 → JSONL 변환과 자동 검사.

사용: python scripts/convert.py [--input data/raw/cases.xlsx] [--output data/cases.jsonl] [--force]
오류(error)가 있으면 JSONL을 만들지 않는다. 경고(warning)는 알리기만 한다.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")

from app.cases import read_excel, validate, write_jsonl  # noqa: E402
from app.config import load_settings, resolve  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="엑셀 사례를 JSONL로 변환하고 검사한다.")
    ap.add_argument("--config")
    ap.add_argument("--input", help="엑셀 경로(기본: 설정의 data.excel)")
    ap.add_argument("--sheet", help="시트 이름(기본: 설정의 data.sheet)")
    ap.add_argument("--output", help="JSONL 경로(기본: 설정의 data.cases)")
    ap.add_argument("--force", action="store_true", help="오류가 있어도 JSONL을 만든다")
    args = ap.parse_args()

    s = load_settings(args.config)
    src = resolve(args.input or s["data"]["excel"])
    out = resolve(args.output or s["data"]["cases"])
    try:
        cases = read_excel(src, args.sheet or s["data"]["sheet"])
    except (FileNotFoundError, ValueError) as e:
        print(f"엑셀을 읽지 못했습니다: {e}")
        return 1

    print(f"읽은 사례: {len(cases)}건 ({src.name})")
    for status, n in Counter(c["status"] or "(빈 값)" for c in cases).most_common():
        print(f"  - {status}: {n}건")

    issues = validate(cases)
    errors = [i for i in issues if i["level"] == "error"]
    warnings = [i for i in issues if i["level"] == "warning"]
    for title, items in (("오류", errors), ("경고", warnings)):
        if items:
            print(f"\n[{title} {len(items)}건]")
            for i in items:
                print(f"  {i['id']} / {i['column']}: {i['message']}")

    if errors and not args.force:
        print("\n오류가 있어 JSONL을 만들지 않았습니다. 엑셀을 고친 뒤 다시 실행하세요(--force로 강제 가능).")
        return 1
    write_jsonl(out, cases)
    print(f"\n{len(cases)}건을 저장했습니다: {out}")
    included = s["data"].get("include_statuses", [])
    print(f"챗봇이 쓰는 상태(설정): {', '.join(included)} — '사용 중지'는 항상 제외")
    return 0


if __name__ == "__main__":
    sys.exit(main())
