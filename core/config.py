"""Settings loaded from the environment and .env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


def _resolve_path(root: Path, raw: str, default: Path) -> Path:
    path = Path(raw) if raw else default
    if not path.is_absolute():
        path = root / path
    return path.resolve()


@dataclass(frozen=True)
class Settings:
    root: Path
    host: str
    port: int
    db_path: Path
    log_dir: Path
    experiments_dir: Path
    console_url: str
    console_username: str
    console_password: str
    agents_url: str
    executor_url: str
    callback_url: str
    executor_skill_dir: Path
    skill_path: Path


def load_settings(root: Path = ROOT) -> Settings:
    load_dotenv(root / ".env")
    db = os.environ.get("RESEARCH_DB", "").strip()
    experiments = os.environ.get("EXPERIMENTS_DIR", "").strip()
    skill_dir = os.environ.get("EXECUTOR_SKILL_DIR", "").strip()
    return Settings(
        root=root,
        host=os.environ.get("RESEARCH_HOST", "127.0.0.1"),
        port=int(os.environ.get("RESEARCH_PORT", "8791")),
        db_path=_resolve_path(root, db, root / "data" / "research.sqlite"),
        log_dir=root / "logs",
        experiments_dir=_resolve_path(root, experiments, root / "runs"),
        console_url=os.environ.get("CONSOLE_URL", "http://127.0.0.1:8000").rstrip("/"),
        console_username=os.environ.get("CONSOLE_USERNAME", "public") or "public",
        console_password=os.environ.get("CONSOLE_PASSWORD", "public") or "public",
        agents_url=os.environ.get("AGENTS_URL", "http://127.0.0.1:8790").rstrip("/"),
        executor_url=os.environ.get("EXECUTOR_URL", "http://127.0.0.1:8796").rstrip("/"),
        callback_url=os.environ.get(
            "RESEARCH_CALLBACK_URL",
            "http://127.0.0.1:8791/callbacks/executor",
        ).rstrip("/"),
        executor_skill_dir=_resolve_path(
            root,
            skill_dir,
            root.parent / "executor" / ".cursor" / "skills" / "executor-builds",
        ),
        skill_path=(root / "skills" / "experiment-author" / "skill.md").resolve(),
    )
