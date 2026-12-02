"""Client settings: explicit arguments first, then the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Optional

from .errors import ConfigurationError

ENV_URL = "RP_API_URL"
ENV_SITE = "RP_API_SITE"
ENV_KEY = "RP_API_KEY"

BACKOFF_BASE = 0.5
BACKOFF_MAX = 30.0


@dataclass(frozen=True)
class Settings:
    base_url: str
    site: str
    api_key: str = field(repr=False)
    timeout: float = 30.0
    max_retries: int = 2


def normalize_base_url(url: str) -> str:
    url = url.strip().rstrip("/")
    if url.endswith("/v1"):
        url = url[: -len("/v1")]
    return url


def resolve_settings(
    base_url: Optional[str] = None,
    site: Optional[str] = None,
    api_key: Optional[str] = None,
    *,
    timeout: float = 30.0,
    max_retries: int = 2,
) -> Settings:
    values = {
        "base_url": (base_url or os.environ.get(ENV_URL), ENV_URL),
        "site": (site or os.environ.get(ENV_SITE), ENV_SITE),
        "api_key": (api_key or os.environ.get(ENV_KEY), ENV_KEY),
    }
    missing = [f"{name} (or {env})" for name, (value, env) in values.items() if not value]
    if missing:
        raise ConfigurationError("missing client settings: " + ", ".join(missing))
    if max_retries < 0:
        raise ConfigurationError("max_retries must be zero or more")
    return Settings(
        base_url=normalize_base_url(values["base_url"][0]),
        site=values["site"][0],
        api_key=values["api_key"][0],
        timeout=timeout,
        max_retries=max_retries,
    )
