"""핵심 동작 테스트. 실제 사례 없이 가짜 사례로 돈다.

실행: python -m unittest discover -s tests
"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.answer import decide  # noqa: E402
from app.cases import filter_by_status, validate, write_jsonl  # noqa: E402
from app.config import EXAMPLE_SETTINGS, ConfigError, load_settings, validate_settings  # noqa: E402
from app.search import Searcher, VectorIndex, keyword_matches  # noqa: E402
from app.service import ChatService  # noqa: E402

FAKE = [
    {"id": "IT-901", "category": "프린터", "title": "가짜 프린터 용지 걸림", "symptom": "출력 중 용지 걸림 표시",
     "keywords": "용지 걸림, E-101", "condition": "사무실 공용 프린터", "check": "표시 코드 확인",
     "action": "1. 앞 덮개를 연다.\n2. 걸린 용지를 뺀다.", "escalation": "", "success": "출력됨",
     "source": "", "verified_at": "", "status": "검증 대기", "source_row": 2},
    {"id": "IT-902", "category": "메신저", "title": "가짜 메신저 로그인 실패", "symptom": "메신저 로그인 창에서 실패 표시",
     "keywords": "로그인 실패, M-77", "condition": "Windows PC", "check": "오류 코드 확인",
     "action": "1. 메신저를 종료한다.\n2. 다시 실행한다.", "escalation": "계속되면 담당자 문의", "success": "로그인됨",
     "source": "", "verified_at": "", "status": "검증 대기", "source_row": 3},
    {"id": "IT-903", "category": "기타", "title": "가짜 중지 사례", "symptom": "중지됨", "keywords": "", "condition": "",
     "check": "", "action": "1. 없음", "escalation": "", "success": "없음", "source": "", "verified_at": "",
     "status": "사용 중지", "source_row": 4},
]


class ValidateTest(unittest.TestCase):
    def test_clean_cases_have_no_errors(self):
        self.assertEqual([i for i in validate(FAKE) if i["level"] == "error"], [])

    def test_detects_problems(self):
        bad = copy.deepcopy(FAKE[:2])
        bad[1]["id"] = "IT-901"
        bad[0]["status"] = "확인중"
        bad[0]["check"] = "원문에 기록됨"
        bad[0]["action"] = "앞 덮개를 연다. 용지를 뺀다. 다시 출력한다."
        msgs = [(i["level"], i["column"]) for i in validate(bad)]
        self.assertIn(("error", "사례 ID"), msgs)
        self.assertIn(("error", "검증 상태"), msgs)
        self.assertIn(("warning", "확인 방법"), msgs)
        self.assertIn(("warning", "직원 조치"), msgs)

    def test_status_filter_always_drops_stopped(self):
        ids = [c["id"] for c in filter_by_status(FAKE, ["검증 대기", "사용 중지"])]
        self.assertEqual(ids, ["IT-901", "IT-902"])


class SearchTest(unittest.TestCase):
    def test_keyword_match_ignores_case_and_spaces(self):
        self.assertEqual(keyword_matches("e-101 오류가 떠요", FAKE[0]), ["E-101"])
        self.assertEqual(keyword_matches("로그인실패가 나요", FAKE[1]), ["로그인 실패"])

    def test_decide_branches(self):
        cfg = {"min_score": 0.3, "ambiguity_gap": 0.05, "max_candidates": 3}
        self.assertEqual(decide([{"id": "a", "score": 0.1}], cfg)[0], "no_evidence")
        self.assertEqual(decide([{"id": "a", "score": 0.8}, {"id": "b", "score": 0.5}], cfg)[0], "answer")
        d, picked = decide([{"id": "a", "score": 0.8}, {"id": "b", "score": 0.78}], cfg)
        self.assertEqual((d, [p["id"] for p in picked]), ("clarify", ["a", "b"]))
        # 2위가 min_score보다 낮아도 1위와 붙어 있으면 확인 질문
        d, picked = decide([{"id": "a", "score": 0.31}, {"id": "b", "score": 0.29}], cfg)
        self.assertEqual((d, [p["id"] for p in picked]), ("clarify", ["a", "b"]))

    def test_shared_keyword_gets_no_bonus(self):
        # '공통 오류'는 두 사례 모두에 있어 사례를 가르지 못한다 → 가산점 없음. 고유 코드만 가산점.
        cases = copy.deepcopy(FAKE[:2])
        cases[0]["keywords"] += ", 공통 오류"
        cases[1]["keywords"] += ", 공통 오류"

        class ZeroEmbedder:
            def embed(self, texts):
                return [[1.0] for _ in texts]

        index = VectorIndex([c["id"] for c in cases], [[0.0], [0.0]], {})
        s = Searcher(cases, index, ZeroEmbedder(), {"keyword_weight": 0.2})
        r = {x["id"]: x for x in s.search("공통 오류가 떠요")}
        self.assertEqual((r["IT-901"]["keyword"], r["IT-902"]["keyword"]), (0, 0))
        self.assertEqual(r["IT-901"]["matched"], ["공통 오류"])  # 일치 표시는 남긴다
        self.assertEqual(s.search("E-101 공통 오류")[0]["id"], "IT-901")


class ConfigTest(unittest.TestCase):
    def test_example_settings_load(self):
        load_settings(EXAMPLE_SETTINGS)

    def test_ollama_preset_loads(self):
        s = load_settings(EXAMPLE_SETTINGS.parent / "settings.ollama.example.toml")
        self.assertEqual(s["embedding"]["model"], "bge-m3")

    def test_default_must_be_enabled(self):
        s = load_settings(EXAMPLE_SETTINGS)
        s["generation"]["enabled"] = ["luna"]
        with self.assertRaises(ConfigError):
            validate_settings(s)


class ServiceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        tmp = Path(self.tmp.name)
        write_jsonl(tmp / "cases.jsonl", FAKE)
        self.s = load_settings(EXAMPLE_SETTINGS)
        self.s["data"]["cases"] = str(tmp / "cases.jsonl")
        self.s["data"]["index_dir"] = str(tmp / "index")
        self.s["log"]["path"] = str(tmp / "log.jsonl")
        self.svc = ChatService(self.s)

    def tearDown(self):
        self.tmp.cleanup()

    def test_answer_flow_and_log(self):
        r = self.svc.ask("E-101 용지 걸림이 떠요")
        self.assertEqual(r["type"], "answer")
        self.assertEqual(r["case"]["id"], "IT-901")
        self.assertIn("1. 앞 덮개를 연다.", r["case"]["action"])  # 원문 그대로
        log = [json.loads(l) for l in Path(self.s["log"]["path"]).read_text(encoding="utf-8").splitlines()]
        self.assertEqual(log[-1]["case_id"], "IT-901")

    def test_stopped_case_is_not_searchable(self):
        self.assertNotIn("IT-903", self.svc.by_id)

    def test_pick_candidate_answers_that_case(self):
        r = self.svc.ask("", case_id="IT-902")
        self.assertEqual((r["type"], r["case"]["id"]), ("answer", "IT-902"))

    def test_out_of_scope(self):
        self.assertEqual(self.svc.ask("주차 등록은 어디서 하나요")["type"], "no_evidence")


if __name__ == "__main__":
    unittest.main()
