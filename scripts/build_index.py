"""검색 인덱스 생성. 검색안(A/B)별로 data/index/<안>.json을 만든다.

사용: python scripts/build_index.py [--variants A B]
서버는 인덱스가 없거나 데이터·설정과 맞지 않으면 메모리에서 다시 만들기 때문에,
mock에서는 이 단계를 건너뛰어도 된다. 실제 임베딩 모델을 쓸 때는 미리 만들어 두는 편이 빠르다.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")

from app.config import load_settings  # noqa: E402
from app.models import ModelError, make_embedder  # noqa: E402
from app.search import VectorIndex  # noqa: E402
from app.service import index_path, load_cases  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="검색 인덱스를 만든다.")
    ap.add_argument("--config")
    ap.add_argument("--variants", nargs="*", help="만들 검색안(기본: 설정의 모든 검색안)")
    args = ap.parse_args()

    s = load_settings(args.config)
    cases = load_cases(s)
    embedder = make_embedder(s["embedding"])
    variants = args.variants or list(s["search"]["variants"])
    for v in variants:
        if v not in s["search"]["variants"]:
            print(f"알 수 없는 검색안: {v}")
            return 1
        started = time.perf_counter()
        try:
            idx = VectorIndex.build(cases, embedder, s["search"]["variants"][v], s["embedding"].get("doc_prefix", ""))
        except ModelError as e:
            print(f"임베딩 실패: {e}")
            return 1
        path = index_path(s, v)
        idx.save(path)
        print(f"검색안 {v}: {len(cases)}건, {embedder.name}, {time.perf_counter() - started:.1f}초 → {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
