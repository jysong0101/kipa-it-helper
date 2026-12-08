"""질문 처리의 중심. 서버와 평가 스크립트가 함께 쓴다."""
from __future__ import annotations

import datetime as dt
import json
import threading
import time
import uuid
from pathlib import Path

from .answer import candidate_view, case_view, decide, prompt_user_message
from .cases import filter_by_status, read_jsonl
from .config import resolve
from .models import ModelError, make_embedder, make_generator
from .search import Searcher, VectorIndex, fingerprint, search_text


def load_cases(settings: dict) -> list[dict]:
    path = resolve(settings["data"]["cases"])
    if not path.exists():
        raise FileNotFoundError(
            f"사례 파일이 없습니다: {path}\n먼저 'python scripts/convert.py'로 엑셀을 변환하세요.")
    return filter_by_status(read_jsonl(path), settings["data"].get("include_statuses", ["검증 완료"]))


def index_path(settings: dict, variant: str) -> Path:
    return resolve(settings["data"]["index_dir"]) / f"{variant}.json"


def load_or_build_index(settings: dict, cases: list[dict], embedder, variant: str) -> tuple[VectorIndex, str]:
    """저장된 인덱스가 지금 데이터·설정과 맞으면 쓰고, 아니면 메모리에서 새로 만든다."""
    fields = settings["search"]["variants"][variant]
    prefix = settings["embedding"].get("doc_prefix", "")
    expected = fingerprint([prefix + search_text(c, fields) for c in cases], embedder.name)
    path = index_path(settings, variant)
    if path.exists():
        idx = VectorIndex.load(path)
        if idx.meta.get("fingerprint") == expected:
            return idx, f"저장된 인덱스 사용: {path.name}"
        note = f"저장된 인덱스({path.name})가 현재 데이터·설정과 달라 메모리에서 다시 만들었습니다."
    else:
        note = "저장된 인덱스가 없어 메모리에서 만들었습니다."
    return VectorIndex.build(cases, embedder, fields, prefix), note


class ChatService:
    def __init__(self, settings: dict, variant: str | None = None):
        self.s = settings
        self.variant = variant or settings["search"]["variant"]
        self.cases = load_cases(settings)
        self.by_id = {c["id"]: c for c in self.cases}
        self.embedder = make_embedder(settings["embedding"])
        self.index, self.index_note = load_or_build_index(settings, self.cases, self.embedder, self.variant)
        self.searcher = Searcher(self.cases, self.index, self.embedder, settings["search"],
                                 settings["embedding"].get("query_prefix", ""))
        gen = settings["generation"]
        timeout = gen.get("timeout_seconds", 60)
        self.default_model = gen["default"]
        self.enabled_models = list(gen.get("enabled", [self.default_model]))
        self.generators = {n: make_generator(n, gen["profiles"][n], timeout) for n in self.enabled_models}
        ans = settings["answer"]
        self.mode = ans["mode"]
        self.prompt = resolve(ans["prompt_intro" if self.mode == "verbatim" else "prompt_generate"]).read_text(encoding="utf-8")
        self.session_ttl = ans.get("session_ttl_minutes", 30) * 60
        self.sessions: dict[str, dict] = {}
        self.lock = threading.Lock()
        self.log_path = resolve(settings["log"]["path"])

    # ---------- 세션(확인 질문 이후 대화를 이어 받기) ----------

    def _get_session(self, sid: str | None) -> tuple[str, dict]:
        now = time.time()
        with self.lock:
            for k in [k for k, v in self.sessions.items() if now - v["t"] > self.session_ttl]:
                del self.sessions[k]
            if not sid or sid not in self.sessions:
                sid = sid or uuid.uuid4().hex
                self.sessions[sid] = {"t": now, "pending": None}
            sess = self.sessions[sid]
            sess["t"] = now
            return sid, sess

    # ---------- 질문 처리 ----------

    def ask(self, question: str, session_id: str | None = None, case_id: str | None = None,
            model: str | None = None) -> dict:
        started = time.perf_counter()
        sid, sess = self._get_session(session_id)
        model_name = model if model in self.generators else self.default_model
        pending = sess.get("pending")
        results: list[dict] = []

        if case_id:  # 확인 질문에서 후보를 골랐을 때
            if case_id not in self.by_id:
                raise ValueError(f"알 수 없는 사례 ID: {case_id}")
            used_question = pending["question"] if pending else question
            decision, picked = "answer", [{"id": case_id}]
        elif pending:  # 확인 질문 뒤 직원이 상황을 글로 답했을 때: 후보 안에서 다시 찾는다
            used_question = f"{pending['question']} {question}"
            results = self.searcher.search(used_question, restrict=set(pending["candidates"]))
            decision, picked = decide(results, self.s["search"])
            if decision == "no_evidence":
                results = self.searcher.search(used_question)
                decision, picked = decide(results, self.s["search"])
        else:
            used_question = question
            results = self.searcher.search(question)
            decision, picked = decide(results, self.s["search"])

        resp = {
            "query_id": uuid.uuid4().hex,
            "session_id": sid,
            "type": decision,
            "message": "",
            "case": None,
            "candidates": [],
            "display": self.mode,
            "model": model_name,
            "search": results,
            "usage": None,
            "error": None,
        }
        ans = self.s["answer"]
        if decision == "answer":
            case = self.by_id[picked[0]["id"]]
            resp["case"] = case_view(case)
            try:
                out = self.generators[model_name].generate(self.prompt, prompt_user_message(used_question, case))
                resp["message"], resp["usage"] = out["text"], out["usage"]
            except ModelError as e:
                resp["error"] = str(e)
                resp["display"] = "verbatim"
                resp["message"] = ans.get("intro_fallback", "")
            sess["pending"] = None
        elif decision == "clarify":
            resp["message"] = ans["clarify_message"]
            resp["candidates"] = [candidate_view(self.by_id[r["id"]]) for r in picked]
            sess["pending"] = {"question": used_question, "candidates": [r["id"] for r in picked]}
        else:
            resp["message"] = ans["no_evidence_message"]
            sess["pending"] = None

        resp["elapsed_ms"] = round((time.perf_counter() - started) * 1000)
        self._log({"kind": "ask", "query_id": resp["query_id"], "session_id": sid, "question": question,
                   "used_question": used_question, "picked_case": case_id, "type": decision,
                   "case_id": resp["case"]["id"] if resp["case"] else None,
                   "candidates": [c["id"] for c in resp["candidates"]], "model": model_name,
                   "variant": self.variant, "embedding": self.embedder.name,
                   "top": [(r["id"], r["score"]) for r in results[:3]], "usage": resp["usage"],
                   "elapsed_ms": resp["elapsed_ms"], "error": resp["error"]})
        return resp

    def explain(self, question: str) -> dict:
        """시연 화면용: 모든 사례의 점수와 판정 근거를 돌려준다. 생성 모델·세션·로그를 쓰지 않는다."""
        started = time.perf_counter()
        results = self.searcher.search(question, limit=len(self.cases))
        elapsed = round((time.perf_counter() - started) * 1000)
        decision, picked = decide(results, self.s["search"])
        for r in results:
            c = self.by_id[r["id"]]
            r.update(title=c["title"], category=c["category"],
                     bonus_terms=[t for t in r["matched"] if self.searcher._distinct(t)])
        cfg = self.s["search"]
        return {
            "question": question,
            "decision": decision,
            "picked": [p["id"] for p in picked],
            "results": results,
            "elapsed_ms": elapsed,
            "variant": self.variant,
            "fields": self.s["search"]["variants"][self.variant],
            "embedding": self.embedder.name,
            "settings": {k: cfg.get(k) for k in ("min_score", "ambiguity_gap", "max_candidates",
                                                 "keyword_weight", "keyword_max_cases")},
        }

    def feedback(self, query_id: str, value: str, comment: str = "") -> None:
        if value not in ("resolved", "unresolved"):
            raise ValueError("value는 resolved 또는 unresolved여야 합니다.")
        self._log({"kind": "feedback", "query_id": query_id, "value": value, "comment": comment[:500]})

    def _log(self, record: dict) -> None:
        record = {"time": dt.datetime.now().isoformat(timespec="seconds"), **record}
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.lock, open(self.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
