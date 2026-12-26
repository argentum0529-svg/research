"""Read the console2 catalog. Secret values are never written into a pack."""

from __future__ import annotations

from typing import Any

import httpx

from core.config import Settings

_SECRET_KEYS = {
    "env",
    "env_sealed",
    "api_key",
    "api_secret",
    "access_token",
    "password",
    "secret",
    "token",
    "broker_api_key",
    "broker_api_secret",
}


class ConsoleError(RuntimeError):
    """The catalog could not be read."""


def _strip(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _strip(item)
            for key, item in value.items()
            if str(key).strip().lower() not in _SECRET_KEYS
        }
    if isinstance(value, list):
        return [_strip(item) for item in value]
    return value


def fetch_catalog(settings: Settings) -> dict[str, list[dict[str, Any]]]:
    timeout = httpx.Timeout(20.0)
    try:
        with httpx.Client(base_url=settings.console_url, timeout=timeout, follow_redirects=False) as client:
            csrf = client.get("/auth/csrf/")
            csrf.raise_for_status()
            token = csrf.json().get("csrfToken")
            if not isinstance(token, str) or not token:
                raise ConsoleError("console csrf response missing csrfToken")
            login = client.post(
                "/auth/login/",
                json={
                    "username": settings.console_username,
                    "password": settings.console_password,
                },
                headers={"X-CSRFToken": token, "Referer": settings.console_url + "/"},
            )
            if login.status_code != 200:
                raise ConsoleError(f"console login failed: {login.status_code}")
            feeds = client.get("/resources/", params={"type": "feed"})
            hosts = client.get("/resources/", params={"type": "host"})
            if feeds.status_code != 200:
                raise ConsoleError(f"feed catalog failed: {feeds.status_code}")
            if hosts.status_code != 200:
                raise ConsoleError(f"host catalog failed: {hosts.status_code}")
            feed_rows = feeds.json()
            host_rows = hosts.json()
    except httpx.HTTPError as exc:
        raise ConsoleError(f"console request failed: {exc}") from exc
    if not isinstance(feed_rows, list) or not isinstance(host_rows, list):
        raise ConsoleError("catalog response must be a list")
    return {
        "feeds": [_strip(row) for row in feed_rows if isinstance(row, dict)],
        "hosts": [_strip(row) for row in host_rows if isinstance(row, dict)],
    }
