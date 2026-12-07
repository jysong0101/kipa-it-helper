"""평가: 질문 세트를 검색안(A/B)별로 돌려 정답 사례 순위와 분기(답변·확인 질문·근거 부족)를 기록한다.

사용: python scripts/evaluate.py [--questions eval/questions.json] [--variants A B] [--with-answer]
결과는 data/eval/에 CSV(엑셀에서 바로 열림)로 저장된다.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")

from app.answer import decide  # noqa: E402
from app.config import ROOT, load_settings, resolve  # noqa: E402
from app.service import ChatService  # noqa: E402


def rank_of(case_id: str, ids: list[str]) -> int | None:
    return ids.index(case_id) + 1 if case_id in ids else None


def judge_search(expected: list[str], ids: list[str], top_k: int) -> tuple[str, str]:
    """반환: (판정, 순위 표시). 정답 1건은 1위 통과·3위 이내 부분 통과, 묶음은 묶음 크기 이내 통과."""
    if not expected:
        return "-", ""
    ranks = [rank_of(e, ids) for e in expected]
    shown = ", ".join(f"{e}:{r or '-'}" for e, r in zip(expected, ranks))
    if any(r is None for r in ranks):
        return "실패", shown
    worst = max(ranks)
    if len(expected) == 1:
        return ("통과" if worst == 1 else "부분 통과" if worst <= 3 else "실패"), shown
    return ("통과" if worst <= len(expected) else "부분 통과" if worst <= top_k else "실패"), shown


def main() -> int:
    ap = argparse.ArgumentParser(description="질문 세트로 검색과 분기를 평가한다.")
    ap.add_argument("--config")
    ap.add_argument("--questions", default="eval/questions.json")
    ap.add_argument("--variants", nargs="*")
    ap.add_argument("--with-answer", action="store_true", help="답변 분기일 때 생성 모델도 호출해 시간·토큰을 기록")
    ap.add_argument("--model", help="--with-answer에서 쓸 생성 프로필(기본: generation.default)")
    ap.add_argument("--out")
    args = ap.parse_args()

    s = load_settings(args.config)
    questions = json.loads(resolve(args.questions).read_text(encoding="utf-8"))
    variants = args.variants or list(s["search"]["variants"])
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    out = resolve(args.out) if args.out else ROOT / "data" / "eval" / f"results-{stamp}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)

    rows = []
    for v in variants:
        svc = ChatService(s, variant=v)
        top_k = s["search"].get("top_k", 5)
        print(f"\n=== 검색안 {v} ({', '.join(s['search']['variants'][v])}) / {svc.embedder.name} / {svc.index_note}")
        counts: dict[str, int] = {}
        for q in questions:
            started = time.perf_counter()
            results = svc.searcher.search(q["question"])
            decision, _ = decide(results, s["search"])
            ids = [r["id"] for r in results]
            verdict, ranks = judge_search(q.get("expected", []), ids, top_k)
            exp_dec = q.get("expect_decision", "")
            dec_ok = "" if not exp_dec else ("일치" if decision == exp_dec else "불일치")
            usage, gen_ms, answer_text, answer_err = None, "", "", ""
            if args.with_answer and decision == "answer":
                r = svc.ask(q["question"], model=args.model)
                usage, gen_ms = r.get("usage"), r.get("elapsed_ms")
                answer_text, answer_err = r.get("message", ""), r.get("error") or ""
            counts[verdict] = counts.get(verdict, 0) + 1
            rows.append({
                "검색안": v, "질문 ID": q["id"], "유형": q.get("type", ""), "질문": q["question"],
                "정답": " ".join(q.get("expected", [])), "정답 순위": ranks, "검색 판정": verdict,
                "분기": decision, "기대 분기": exp_dec, "분기 판정": dec_ok,
                "1위": ids[0] if ids else "", "1위 점수": results[0]["score"] if results else "",
                "2위": ids[1] if len(ids) > 1 else "", "2위 점수": results[1]["score"] if len(results) > 1 else "",
                "키워드 일치": "; ".join(f"{r['id']}:{'/'.join(r['matched'])}" for r in results if r["matched"]),
                "검색 ms": round((time.perf_counter() - started) * 1000) if not gen_ms else "",
                "답변 ms": gen_ms, "입력 토큰": (usage or {}).get("input_tokens", ""),
                "출력 토큰": (usage or {}).get("output_tokens", ""),
                "답변 문장": answer_text, "모델 오류": answer_err, "메모": q.get("note", ""),
            })
            print(f"  {q['id']:<4} {verdict:<5} {ranks:<40} 분기 {decision}{' ('+dec_ok+')' if dec_ok else ''}")
        print("  요약: " + ", ".join(f"{k} {n}건" for k, n in counts.items()))

    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"\n결과 저장: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
