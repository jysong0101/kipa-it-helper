"""문자열 정규화."""
from __future__ import annotations

import re
import unicodedata


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").lower()
    return re.sub(r"\s+", " ", text).strip()


def split_terms(text: str) -> list[str]:
    """검색어·오류코드 칸을 쉼표와 줄바꿈으로 나눈다."""
    return [t.strip() for t in re.split(r"[,\n]", text or "") if t.strip()]
