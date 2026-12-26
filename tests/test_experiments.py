"""Experiment pack, question loop, and jailed file reads."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any
from unittest.mock import patch

from fastapi.testclient import TestClient

import main
from core.console import _strip


def _git_repo(path: Path) -> str:
    path.mkdir(parents=True, exist_ok=True)
    (path / "AGENTS.md").write_text("# Feed\n", encoding="utf-8")
    (path / "agents").mkdir()
    (path / "agents" / "dag.md").write_text("dag notes\n", encoding="utf-8")
    subprocess.run(["git", "init"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "research@example.com"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.name", "Research"], cwd=path, check=True)
    subprocess.run(["git", "config", "commit.gpgsign", "false"], cwd=path, check=True)
    subprocess.run(["git", "add", "."], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=path, check=True, capture_output=True)
    return str(path)


def _catalog(git_url: str, extra_feed: dict[str, Any] | None = None) -> dict[str, Any]:
    feed = {
        "id": 1,
        "type": "feed",
        "name": "nse-equity",
        "slug": "nse-equity",
        "git_url": git_url,
        "spec": {"agent_doc": "AGENTS.md", "env_sealed": "sealed-secret", "env_keys": ["BROKER_API_KEY"]},
    }
    feeds = [_strip(feed)]
    if extra_feed is not None:
        feeds.append(_strip(extra_feed))
    return {
        "feeds": feeds,
        "hosts": [{"id": 2, "type": "host", "name": "mac", "slug": "mac"}],
    }


def _asking_snapshot() -> dict[str, Any]:
    return {
        "status": "ok",
        "output": {
            "phase": "asking",
            "questions": ["Which date range should this experiment use?"],
            "understanding": "",
            "run_id": "inner-ask",
            "trace_ids": ["inner-ask"],
        },
        "tools": [],
        "events": [],
        "steps": [],
        "usage": {"input_tokens": 10, "output_tokens": 4},
        "duration_ms": 12,
    }


def _ready_snapshot() -> dict[str, Any]:
    return {
        "status": "ok",
        "output": {
            "phase": "ready",
            "questions": [],
            "understanding": "Compare HAL open momentum on nse-equity.",
            "run_id": "inner-author",
            "trace_ids": ["inner-ask", "inner-author"],
        },
        "tools": [],
        "events": [],
        "steps": [],
        "usage": {"input_tokens": 20, "output_tokens": 8},
        "duration_ms": 40,
    }


def test_strip_omits_sealed_env() -> None:
    cleaned = _strip({"spec": {"env_sealed": "abc", "agent_doc": "AGENTS.md"}, "git_url": "x"})
    assert "env_sealed" not in cleaned["spec"]
    assert cleaned["spec"]["agent_doc"] == "AGENTS.md"


def test_pack_layout_clone_once_and_sealed_omitted(tmp_path: Path) -> None:
    repo = _git_repo(tmp_path / "feed-src")
    catalog = _catalog(
        repo,
        extra_feed={
            "id": 3,
            "type": "feed",
            "name": "nse-equity-copy",
            "slug": "nse-equity-copy",
            "git_url": repo,
            "spec": {"env_sealed": "another-secret"},
        },
    )
    clones = {"n": 0}
    real_clone = __import__("core.pack", fromlist=["_clone_feed"])._clone_feed

    def _clone(git_url: str, dest: Path) -> str:
        clones["n"] += 1
        commit = real_clone(git_url, dest)
        return str(commit)

    with patch("apis.experiments.router.fetch_catalog", return_value=catalog), patch(
        "core.experiment_job.start_skill_run", return_value="outer-1"
    ), patch("core.experiment_job.wait_for_run", return_value=_asking_snapshot()), patch(
        "core.pack._clone_feed", side_effect=_clone
    ):
        with TestClient(main.app) as client:
            task_id = client.post("/tasks", json={}).json()["id"]
            client.post(f"/tasks/{task_id}/messages", json={"content": "Study HAL after the open"})
            created = client.post("/experiments", json={"task_id": task_id})
            assert created.status_code == 200
            experiment = created.json()
            folder = Path(experiment["folder"])
            assert folder.is_absolute()
            assert (folder / "skill.md").is_file()
            assert (folder / "chat.md").is_file()
            assert (folder / "resources" / "feeds.json").is_file()
            assert (folder / "resources" / "hosts.json").is_file()
            assert (folder / "executor" / "SKILL.md").is_file()
            assert (folder / "out").is_dir()
            assert list((folder / "out").iterdir()) == []
            feeds = json.loads((folder / "resources" / "feeds.json").read_text(encoding="utf-8"))
            assert len(feeds) == 2
            assert feeds[0]["commit"]
            assert feeds[0]["commit"] == feeds[1]["commit"]
            dumped = json.dumps(feeds)
            assert "env_sealed" not in dumped
            assert "sealed-secret" not in dumped
            assert (folder / "resources" / "feeds" / "nse-equity" / "AGENTS.md").is_file()
            assert (folder / "resources" / "feeds" / "nse-equity-copy" / "AGENTS.md").is_file()
            assert clones["n"] == 1


def test_failed_clone_does_not_start_agent(tmp_path: Path) -> None:
    catalog = _catalog(str(tmp_path / "missing-feed.git"))
    started = {"count": 0}

    def _start(*_args: object, **_kwargs: object) -> str:
        started["count"] += 1
        return "outer-fail"

    with patch("apis.experiments.router.fetch_catalog", return_value=catalog), patch(
        "core.experiment_job.start_skill_run", side_effect=_start
    ):
        with TestClient(main.app) as client:
            task_id = client.post("/tasks", json={}).json()["id"]
            created = client.post("/experiments", json={"task_id": task_id})
            assert created.status_code == 200
            body = created.json()
            assert body["status"] == "failed"
            assert body["error"]
            assert started["count"] == 0


def test_file_api_refuses_parent_path(tmp_path: Path) -> None:
    repo = _git_repo(tmp_path / "feed-src")
    catalog = _catalog(repo)
    with patch("apis.experiments.router.fetch_catalog", return_value=catalog), patch(
        "core.experiment_job.start_skill_run", return_value="outer-1"
    ), patch("core.experiment_job.wait_for_run", return_value=_asking_snapshot()):
        with TestClient(main.app) as client:
            task_id = client.post("/tasks", json={}).json()["id"]
            experiment_id = client.post("/experiments", json={"task_id": task_id}).json()["id"]
            refused = client.get(f"/experiments/{experiment_id}/file", params={"path": "../skill.md"})
            assert refused.status_code == 400
            ok = client.get(f"/experiments/{experiment_id}/file", params={"path": "skill.md"})
            assert ok.status_code == 200
            assert "Experiment author" in ok.json()["content"]


def test_asking_stores_questions_and_answer_starts_second_run(tmp_path: Path) -> None:
    repo = _git_repo(tmp_path / "feed-src")
    catalog = _catalog(repo)
    runs = {"n": 0}

    def _start(*_args: object, **_kwargs: object) -> str:
        runs["n"] += 1
        return f"outer-{runs['n']}"

    def _wait(_settings: object, run_id: str) -> dict[str, Any]:
        if run_id == "outer-1":
            return _asking_snapshot()
        return _ready_snapshot()

    with patch("apis.experiments.router.fetch_catalog", return_value=catalog), patch(
        "core.experiment_job.start_skill_run", side_effect=_start
    ), patch("core.experiment_job.wait_for_run", side_effect=_wait), patch(
        "core.experiment_job.upload_ready_build",
        return_value={"build_id": "build-ready"},
    ):
        with TestClient(main.app) as client:
            task_id = client.post("/tasks", json={}).json()["id"]
            client.post(f"/tasks/{task_id}/messages", json={"content": "Study HAL after the open"})
            created = client.post("/experiments", json={"task_id": task_id}).json()
            assert created["status"] == "asking"
            folder = Path(created["folder"])
            assert list((folder / "out").iterdir()) == []
            detail = client.get(f"/tasks/{task_id}").json()
            roles = [row["role"] for row in detail["messages"]]
            assert "assistant" in roles
            assert "Which date range" in detail["messages"][-1]["content"]
            chat = (folder / "chat.md").read_text(encoding="utf-8")
            assert "Q:" in chat

            answered = client.post(
                f"/experiments/{created['id']}/answers",
                json={"content": "Use 2024-01-01 to 2024-03-31"},
            )
            assert answered.status_code == 200
            ready = client.get(f"/experiments/{created['id']}").json()
            assert ready["status"] == "ready"
            assert ready["executor_build_id"] == "build-ready"
            assert "HAL open momentum" in ready["understanding"]
            assert runs["n"] == 2
            chat = (folder / "chat.md").read_text(encoding="utf-8")
            assert "A:" in chat
            assert "2024-01-01" in chat


def test_relative_experiments_dir_is_stored_absolute(tmp_path: Path, monkeypatch: Any) -> None:
    from core.config import load_settings

    monkeypatch.setenv("EXPERIMENTS_DIR", "runs")
    settings = load_settings(tmp_path)
    assert settings.experiments_dir.is_absolute()
    assert settings.experiments_dir == (tmp_path / "runs").resolve()
