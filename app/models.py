"""임베딩·생성 모델 호출. 모델을 바꿀 때는 이 파일과 설정만 본다.

openai_compat은 OpenAI API와, 같은 형식을 제공하는 로컬 서버(Ollama, vLLM 등)에 쓴다.
외부 패키지 없이 표준 라이브러리(urllib)로 호출한다.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
import zlib

from .text import normalize


class ModelError(Exception):
    pass


def _api_key(env_name: str | None) -> str | None:
    if not env_name:
        return None
    key = os.environ.get(env_name)
    if not key:
        raise ModelError(f"환경 변수 {env_name}가 설정되지 않았습니다.")
    return key


def _post_json(url: str, body: dict, api_key: str | None, timeout: float) -> dict:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")[:500]
        raise ModelError(f"HTTP {e.code}: {detail}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ModelError(f"모델 서버에 연결하지 못했습니다: {e}") from e


# ---------- 임베딩 ----------

class MockEmbedder:
    """모델 없이 흐름을 확인하기 위한 가짜 임베딩.

    글자 2~3개 단위 조각을 해시해 벡터로 만든다. 글자가 겹치면 점수가 오르는 정도의
    단순한 방식이라, 실제 임베딩 모델의 검색 정확도를 대신하지 않는다.
    """

    def __init__(self, dim: int = 512):
        self.dim = dim
        self.name = f"mock-hash-{dim}"

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._one(t) for t in texts]

    def _one(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for word in normalize(text).split():
            w = f"<{word}>"
            for n in (2, 3):
                for i in range(len(w) - n + 1):
                    vec[zlib.crc32(w[i:i + n].encode("utf-8")) % self.dim] += 1.0
        return vec


class OpenAICompatEmbedder:
    def __init__(self, cfg: dict):
        self.model = cfg["model"]
        self.base_url = cfg["base_url"].rstrip("/")
        self.key_env = cfg.get("api_key_env", "")
        self.timeout = cfg.get("timeout_seconds", 30)
        self.name = f"openai_compat:{self.model}"

    def embed(self, texts: list[str]) -> list[list[float]]:
        resp = _post_json(f"{self.base_url}/embeddings", {"model": self.model, "input": texts},
                          _api_key(self.key_env), self.timeout)
        try:
            data = sorted(resp["data"], key=lambda d: d.get("index", 0))
            return [d["embedding"] for d in data]
        except (KeyError, TypeError) as e:
            raise ModelError(f"임베딩 응답 형식을 읽지 못했습니다: {str(resp)[:300]}") from e


def make_embedder(cfg: dict):
    if cfg.get("provider", "mock") == "mock":
        return MockEmbedder(cfg.get("dim", 512))
    return OpenAICompatEmbedder(cfg)


# ---------- 생성 ----------

class MockGenerator:
    """모델 없이 흐름을 확인하기 위한 가짜 생성 모델."""

    def __init__(self, name: str = "mock"):
        self.name = name

    def generate(self, system: str, user: str) -> dict:
        return {
            "text": "[mock] 질문과 가장 가까운 조치 사례입니다. 아래 순서대로 따라 해 보세요.",
            "usage": {"input_tokens": 0, "output_tokens": 0},
        }


class OpenAICompatGenerator:
    def __init__(self, name: str, profile: dict, timeout: float):
        self.name = name
        self.model = profile["model"]
        self.base_url = profile["base_url"].rstrip("/")
        self.key_env = profile.get("api_key_env", "")
        self.params = profile.get("params", {})
        self.timeout = timeout

    def generate(self, system: str, user: str) -> dict:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            **self.params,
        }
        resp = _post_json(f"{self.base_url}/chat/completions", body, _api_key(self.key_env), self.timeout)
        try:
            text = resp["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as e:
            raise ModelError(f"생성 응답 형식을 읽지 못했습니다: {str(resp)[:300]}") from e
        usage = resp.get("usage") or {}
        return {
            "text": text.strip(),
            "usage": {"input_tokens": usage.get("prompt_tokens"), "output_tokens": usage.get("completion_tokens")},
        }


def make_generator(name: str, profile: dict, timeout: float):
    if profile.get("provider") == "mock":
        return MockGenerator(name)
    return OpenAICompatGenerator(name, profile, timeout)
