"""Build one experiment folder: skill, chat, catalog JSON, feed checkouts, empty out/."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from core.config import Settings
from core.console import fetch_catalog

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


class PackError(RuntimeError):
    """The experiment folder cannot be built."""


def experiment_folder_name(task_id: str, experiments_dir: Path) -> str:
    base = f"experiment-{task_id}"
    if not (experiments_dir / base).exists():
        return base
    n = 2
    while (experiments_dir / f"{base}-{n}").exists():
        n += 1
    return f"{base}-{n}"


def write_chat_md(folder: Path, messages: list[dict[str, Any]]) -> None:
    lines = ["# Chat", ""]
    seen_question = False
    for message in messages:
        role = str(message.get("role") or "user")
        content = str(message.get("content") or "").strip()
        if not content:
            continue
        if role == "assistant":
            seen_question = True
            lines.append("Q:")
        elif seen_question:
            lines.append("A:")
        else:
            lines.append("User:")
        lines.append(content)
        lines.append("")
    (folder / "chat.md").write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def _checkout_name(feed: dict[str, Any], used: set[str]) -> str:
    raw = str(feed.get("slug") or feed.get("name") or feed.get("id") or "feed").strip()
    base = _SAFE_NAME.sub("-", raw).strip("-._") or "feed"
    name = base
    n = 2
    while name in used:
        name = f"{base}-{n}"
        n += 1
    used.add(name)
    return name


def _clone_feed(git_url: str, dest: Path) -> str:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        shutil.rmtree(dest)
    result = subprocess.run(
        ["git", "clone", "--depth", "1", "--", git_url, str(dest)],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "git clone failed").strip()
        raise PackError(f"clone failed for {git_url}: {detail}")
    sha = subprocess.run(
        ["git", "-C", str(dest), "rev-parse", "HEAD"],
        check=False,
        capture_output=True,
        text=True,
    )
    if sha.returncode != 0:
        raise PackError(f"could not read commit for {git_url}")
    return sha.stdout.strip()


def _copy_executor_docs(settings: Settings, folder: Path) -> None:
    dest = folder / "executor"
    dest.mkdir(parents=True, exist_ok=True)
    skill = settings.executor_skill_dir / "SKILL.md"
    reference = settings.executor_skill_dir / "reference.md"
    if not skill.is_file() or not reference.is_file():
        raise PackError(f"executor skill docs missing under {settings.executor_skill_dir}")
    shutil.copy2(skill, dest / "SKILL.md")
    shutil.copy2(reference, dest / "reference.md")


def build_experiment_folder(
    settings: Settings,
    task_id: str,
    messages: list[dict[str, Any]],
    catalog: dict[str, list[dict[str, Any]]] | None = None,
    folder: Path | None = None,
) -> Path:
    if not settings.skill_path.is_file():
        raise PackError(f"skill file missing: {settings.skill_path}")
    settings.experiments_dir.mkdir(parents=True, exist_ok=True)
    if folder is None:
        folder = settings.experiments_dir / experiment_folder_name(task_id, settings.experiments_dir)
    folder.mkdir(parents=True, exist_ok=False)
    try:
        shutil.copy2(settings.skill_path, folder / "skill.md")
        write_chat_md(folder, messages)
        data = catalog if catalog is not None else fetch_catalog(settings)
        feeds_dir = folder / "resources" / "feeds"
        feeds_dir.mkdir(parents=True, exist_ok=True)
        cloned: dict[str, str] = {}
        packed_feeds: list[dict[str, Any]] = []
        used_names: set[str] = set()
        for feed in data.get("feeds") or []:
            git_url = str(feed.get("git_url") or "").strip()
            name = _checkout_name(feed, used_names)
            if not git_url:
                raise PackError(f"feed {name} has no git_url")
            checkout = feeds_dir / name
            if git_url in cloned:
                sha = cloned[git_url]
                source = next(
                    feeds_dir / str(item.get("checkout"))
                    for item in packed_feeds
                    if item.get("git_url") == git_url
                )
                if checkout.resolve() != source.resolve():
                    shutil.copytree(source, checkout)
            else:
                sha = _clone_feed(git_url, checkout)
                cloned[git_url] = sha
            row = dict(feed)
            row["checkout"] = name
            row["commit"] = sha
            packed_feeds.append(row)
        (folder / "resources" / "feeds.json").write_text(
            json.dumps(packed_feeds, indent=2) + "\n",
            encoding="utf-8",
        )
        (folder / "resources" / "hosts.json").write_text(
            json.dumps(data.get("hosts") or [], indent=2) + "\n",
            encoding="utf-8",
        )
        _copy_executor_docs(settings, folder)
        (folder / "out").mkdir(parents=True, exist_ok=True)
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return folder
