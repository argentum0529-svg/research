"""Call the agents host for skill runs and traces."""

from __future__ import annotations

import time
from typing import Any

import httpx

from core.config import Settings


class AgentsError(RuntimeError):
    """The agents host could not run or report a skill job."""


def start_skill_run(settings: Settings, experiment_path: str) -> str:
    try:
        response = httpx.post(
            f"{settings.agents_url}/runs",
            json={"kind": "skill", "experiment_path": experiment_path},
            timeout=20.0,
        )
    except httpx.HTTPError as exc:
        raise AgentsError(f"agents request failed: {exc}") from exc
    if response.status_code not in {200, 202}:
        raise AgentsError(f"agents start failed: {response.status_code} {response.text}")
    run_id = response.json().get("run_id")
    if not isinstance(run_id, str) or not run_id:
        raise AgentsError("agents start response missing run_id")
    return run_id


def get_run(settings: Settings, run_id: str) -> dict[str, Any]:
    try:
        response = httpx.get(f"{settings.agents_url}/runs/{run_id}", timeout=20.0)
    except httpx.HTTPError as exc:
        raise AgentsError(f"agents request failed: {exc}") from exc
    if response.status_code == 404:
        raise AgentsError("run not found")
    if response.status_code != 200:
        raise AgentsError(f"agents run failed: {response.status_code}")
    payload = response.json()
    if not isinstance(payload, dict):
        raise AgentsError("agents run response must be an object")
    return payload


def wait_for_run(settings: Settings, run_id: str, timeout_s: float = 600.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        snapshot = get_run(settings, run_id)
        if snapshot.get("status") != "running":
            return snapshot
        time.sleep(0.4)
    raise AgentsError("skill run timed out")


def skill_output(snapshot: dict[str, Any]) -> dict[str, Any]:
    output = snapshot.get("output")
    if isinstance(output, dict):
        return output
    return {}
