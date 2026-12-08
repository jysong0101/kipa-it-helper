"""검색: 검색용 문장 생성, 벡터 인덱스, 키워드 일치, 점수 합산."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
from pathlib import Path

from .text import normalize, split_terms


def search_text(case: dict, fields: list[str]) -> str:
    """설정에서 고른 열만 이어 붙여 검색용 문장을 만든다(A안·B안)."""
    return "\n".join(case.get(f, "") for f in fields if case.get(f))


def _unit(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


def fingerprint(texts: list[str], embedder_name: str) -> str:
    h = hashlib.sha256(embedder_name.encode("utf-8"))
    for t in texts:
        h.update(b"\0" + t.encode("utf-8"))
    return h.hexdigest()


class VectorIndex:
    """사례 ID와 단위 벡터 목록. 사례가 적으므로 질문마다 전체와 코사인 유사도를 계산한다."""

    def __init__(self, ids: list[str], vectors: list[list[float]], meta: dict):
        self.ids = ids
        self.vectors = vectors
        self.meta = meta

    @classmethod
    def build(cls, cases: list[dict], embedder, fields: list[str], doc_prefix: str = "") -> "VectorIndex":
        texts = [doc_prefix + search_text(c, fields) for c in cases]
        vectors = [_unit(v) for v in embedder.embed(texts)] if texts else []
        meta = {
            "built_at": dt.datetime.now().isoformat(timespec="seconds"),
            "embedding": embedder.name,
            "fields": fields,
            "doc_prefix": doc_prefix,
            "count": len(cases),
            "fingerprint": fingerprint(texts, embedder.name),
        }
        return cls([c["id"] for c in cases], vectors, meta)

    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        items = [{"id": i, "vector": [round(x, 6) for x in v]} for i, v in zip(self.ids, self.vectors)]
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"meta": self.meta, "items": items}, f, ensure_ascii=False)

    @classmethod
    def load(cls, path: str | Path) -> "VectorIndex":
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return cls([it["id"] for it in data["items"]], [it["vector"] for it in data["items"]], data["meta"])

    def scores(self, query_vec: list[float]) -> dict[str, float]:
        q = _unit(query_vec)
        return {i: sum(a * b for a, b in zip(v, q)) for i, v in zip(self.ids, self.vectors)}


def keyword_matches(question: str, case: dict, min_len: int = 2) -> list[str]:
    """검색어·오류코드 칸의 항목이 질문에 그대로 들어 있는지 본다(띄어쓰기 무시)."""
    q = normalize(question)
    q_compact = q.replace(" ", "")
    found = []
    for term in split_terms(case.get("keywords", "")):
        n = normalize(term)
        if len(n) < min_len:
            continue
        if n in q or n.replace(" ", "") in q_compact:
            found.append(term)
    return found


def keyword_case_counts(cases: list[dict]) -> dict[str, int]:
    """검색어마다 그 말이 검색어·오류코드 칸에 들어 있는 사례 수를 센다(띄어쓰기 무시)."""
    texts = [normalize(c.get("keywords", "")).replace(" ", "") for c in cases]
    counts = {}
    for c in cases:
        for term in split_terms(c.get("keywords", "")):
            t = normalize(term).replace(" ", "")
            if t and t not in counts:
                counts[t] = sum(1 for x in texts if t in x)
    return counts


class Searcher:
    def __init__(self, cases: list[dict], index: VectorIndex, embedder, search_cfg: dict, query_prefix: str = ""):
        self.cases = cases
        self.index = index
        self.embedder = embedder
        self.cfg = search_cfg
        self.query_prefix = query_prefix
        self.term_counts = keyword_case_counts(cases)

    def _distinct(self, term: str) -> bool:
        """여러 사례에 공통인 검색어(예: 'VDI 접속')는 사례를 가르지 못하므로 가산점을 주지 않는다."""
        limit = self.cfg.get("keyword_max_cases", 1)
        return self.term_counts.get(normalize(term).replace(" ", ""), 1) <= limit

    def search(self, question: str, restrict: set[str] | None = None, limit: int | None = None) -> list[dict]:
        qvec = self.embedder.embed([self.query_prefix + question])[0]
        cosine = self.index.scores(qvec)
        weight = self.cfg.get("keyword_weight", 0.2)
        min_len = self.cfg.get("keyword_min_len", 2)
        results = []
        for c in self.cases:
            if restrict is not None and c["id"] not in restrict:
                continue
            matched = keyword_matches(question, c, min_len)
            kw = min(1.0, 0.5 * sum(1 for t in matched if self._distinct(t)))
            cos = cosine.get(c["id"], 0.0)
            results.append({
                "id": c["id"],
                "score": round(cos + weight * kw, 4),
                "cosine": round(cos, 4),
                "keyword": kw,
                "matched": matched,
            })
        results.sort(key=lambda r: r["score"], reverse=True)
        return results[: limit or self.cfg.get("top_k", 5)]
