"""검색 결과로 답변·확인 질문·근거 부족을 정하고, 화면과 프롬프트에 넘길 내용을 만든다."""
from __future__ import annotations

UI_FIELDS = ["id", "category", "title", "symptom", "condition", "check", "action",
             "escalation", "success", "verified_at", "status"]
PROMPT_FIELDS = [("id", "사례 ID"), ("title", "제목"), ("symptom", "증상"), ("condition", "적용 조건"),
                 ("check", "확인 방법"), ("action", "직원 조치"), ("escalation", "담당자 이관 조건"),
                 ("success", "성공 기준")]


def decide(results: list[dict], cfg: dict) -> tuple[str, list[dict]]:
    """
    - 1위 점수가 min_score 미만 → no_evidence(억지로 안내하지 않음)
    - 1위와 점수 차가 ambiguity_gap 미만인 후보가 있으면 → clarify(구분 질문)
      후보 점수가 min_score보다 낮아도 1위와 붙어 있으면 1위만으로 단정할 근거가 약하므로 함께 묻는다.
    - 그 외 → answer
    """
    min_score = cfg.get("min_score", 0.25)
    gap = cfg.get("ambiguity_gap", 0.03)
    max_c = cfg.get("max_candidates", 3)
    if not results or results[0]["score"] < min_score:
        return "no_evidence", []
    top = results[0]
    close = [r for r in results[1:max_c] if top["score"] - r["score"] < gap]
    if close:
        return "clarify", [top, *close]
    return "answer", [top]


def case_view(case: dict) -> dict:
    return {k: case.get(k, "") for k in UI_FIELDS}


def candidate_view(case: dict) -> dict:
    return {k: case.get(k, "") for k in ("id", "title", "symptom", "condition")}


def prompt_user_message(question: str, case: dict) -> str:
    lines = [f"직원 질문: {question}", "", "[조치 사례]"]
    for key, label in PROMPT_FIELDS:
        value = case.get(key, "")
        lines.append(f"{label}: {value if value else '(없음)'}")
    return "\n".join(lines)
