"""Client settings: explicit arguments first, then the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import List, Optional
from urllib.parse import urlsplit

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


LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def normalize_base_url(url: str) -> str:
    """Check the service root and drop a trailing ``/v1``.

    The API key travels in a header, so plain ``http`` is accepted only for a
    loopback host (a server on this machine).
    """
    url = url.strip().rstrip("/")
    if url.endswith("/v1"):
        url = url[: -len("/v1")]
    parts = urlsplit(url)
    try:
        parts.port
    except ValueError:
        raise ConfigurationError(f"base_url has an invalid port: {url!r}") from None
    if parts.scheme not in ("https", "http") or not parts.hostname:
        raise ConfigurationError(f"base_url must be an https:// URL, got {url!r}")
    if parts.scheme == "http" and parts.hostname not in LOOPBACK_HOSTS:
        raise ConfigurationError("base_url must use https:// (plain http:// is allowed only for localhost)")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise ConfigurationError("base_url must not contain credentials, a query or a fragment")
    return url


def _setting(value: Optional[str], env: str, name: str, missing: List[str]) -> str:
    found = value or os.environ.get(env)
    if not found:
        missing.append(f"{name} (or {env})")
        return ""
    return found


def resolve_settings(
    base_url: Optional[str] = None,
    site: Optional[str] = None,
    api_key: Optional[str] = None,
    *,
    timeout: float = 30.0,
    max_retries: int = 2,
) -> Settings:
    missing: List[str] = []
    url = _setting(base_url, ENV_URL, "base_url", missing)
    site_name = _setting(site, ENV_SITE, "site", missing)
    key = _setting(api_key, ENV_KEY, "api_key", missing)
    if missing:
        raise ConfigurationError("missing client settings: " + ", ".join(missing))
    for name, value in (("site", site_name), ("api_key", key)):
        if not all("!" <= c <= "~" for c in value):
            raise ConfigurationError(f"{name} must be visible ASCII with no spaces or newlines; check for surrounding whitespace")
    if max_retries < 0:
        raise ConfigurationError("max_retries must be zero or more")
    return Settings(
        base_url=normalize_base_url(url),
        site=site_name,
        api_key=key,
        timeout=timeout,
        max_retries=max_retries,
    )
