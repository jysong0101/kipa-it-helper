"""설정 파일(TOML) 읽기와 검증."""
from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCAL_SETTINGS = ROOT / "config" / "settings.toml"
EXAMPLE_SETTINGS = ROOT / "config" / "settings.example.toml"
FIELD_KEYS = {
    "id", "category", "title", "symptom", "keywords", "condition",
    "check", "action", "escalation", "success",
}


class ConfigError(Exception):
    pass


def resolve(path: str | Path) -> Path:
    """설정에 적힌 상대 경로를 저장소 루트 기준 경로로 바꾼다."""
    p = Path(path)
    return p if p.is_absolute() else ROOT / p


def load_settings(path: str | Path | None = None) -> dict:
    if path is None:
        p = LOCAL_SETTINGS if LOCAL_SETTINGS.exists() else EXAMPLE_SETTINGS
    else:
        p = resolve(path)
    if not p.exists():
        raise ConfigError(f"설정 파일이 없습니다: {p}")
    with open(p, "rb") as f:
        settings = tomllib.load(f)
    settings["_path"] = str(p)
    validate_settings(settings)
    return settings


def validate_settings(s: dict) -> None:
    """시작할 때 설정 오류를 잡아 조용히 잘못 동작하지 않게 한다."""
    for section in ("data", "search", "embedding", "generation", "answer", "server", "log"):
        if section not in s:
            raise ConfigError(f"설정에 [{section}] 항목이 없습니다.")

    search = s["search"]
    variants = search.get("variants", {})
    if search.get("variant") not in variants:
        raise ConfigError(f"search.variant '{search.get('variant')}'가 search.variants에 없습니다.")
    for name, fields in variants.items():
        unknown = [f for f in fields if f not in FIELD_KEYS]
        if unknown:
            raise ConfigError(f"검색안 {name}에 알 수 없는 열 키가 있습니다: {unknown}")

    gen = s["generation"]
    profiles = gen.get("profiles", {})
    default = gen.get("default")
    enabled = gen.get("enabled", [default])
    if default not in profiles:
        raise ConfigError(f"generation.default '{default}' 프로필이 없습니다.")
    if default not in enabled:
        raise ConfigError(f"generation.default '{default}'가 generation.enabled에 없습니다.")
    for name in enabled:
        if name not in profiles:
            raise ConfigError(f"generation.enabled의 '{name}' 프로필이 없습니다.")
        prof = profiles[name]
        if prof.get("provider") not in ("mock", "openai_compat"):
            raise ConfigError(f"프로필 '{name}'의 provider는 mock 또는 openai_compat이어야 합니다.")
        if prof["provider"] == "openai_compat":
            if not prof.get("model") or prof["model"].startswith("<"):
                raise ConfigError(f"프로필 '{name}'의 model 값을 채워야 합니다.")
            if not prof.get("base_url"):
                raise ConfigError(f"프로필 '{name}'의 base_url 값을 채워야 합니다.")

    emb = s["embedding"]
    if emb.get("provider") not in ("mock", "openai_compat"):
        raise ConfigError("embedding.provider는 mock 또는 openai_compat이어야 합니다.")
    if emb["provider"] == "openai_compat" and (not emb.get("model") or not emb.get("base_url")):
        raise ConfigError("embedding의 model과 base_url 값을 채워야 합니다.")

    if s["answer"].get("mode") not in ("verbatim", "generate"):
        raise ConfigError("answer.mode는 verbatim 또는 generate여야 합니다.")
