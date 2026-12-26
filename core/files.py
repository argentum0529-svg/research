"""Read files inside one experiment folder. Paths cannot escape the folder."""

from __future__ import annotations

from pathlib import Path
from typing import Any

_SKIP = {".git", "__pycache__", ".venv"}
_MAX_READ = 400_000


class ExperimentPathError(ValueError):
    """The requested path is outside the experiment folder."""


def resolve_experiment_path(folder: Path, raw: str) -> Path:
    text = (raw or "").strip()
    if text == "" or text.startswith("/") or ".." in Path(text).parts:
        raise ExperimentPathError("path is outside the experiment folder")
    root = folder.resolve()
    target = (root / text).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise ExperimentPathError("path is outside the experiment folder") from exc
    return target


def list_tree(folder: Path, relative: str = "") -> list[dict[str, Any]]:
    root = folder.resolve()
    start = root if relative == "" else resolve_experiment_path(root, relative)
    if not start.exists():
        return []
    rows: list[dict[str, Any]] = []
    if start.is_file():
        rel = str(start.relative_to(root))
        return [{"path": rel, "name": start.name, "kind": "file"}]
    for child in sorted(start.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower())):
        if child.name in _SKIP:
            continue
        rel = str(child.relative_to(root))
        if child.is_dir():
            rows.append(
                {
                    "path": rel,
                    "name": child.name,
                    "kind": "dir",
                    "children": list_tree(root, rel),
                }
            )
        else:
            rows.append({"path": rel, "name": child.name, "kind": "file"})
    return rows


def read_experiment_file(folder: Path, raw: str) -> dict[str, Any]:
    target = resolve_experiment_path(folder, raw)
    if not target.is_file():
        raise FileNotFoundError(raw)
    data = target.read_bytes()
    truncated = len(data) > _MAX_READ
    text = data[:_MAX_READ].decode("utf-8", errors="replace")
    return {
        "path": str(target.relative_to(folder.resolve())),
        "content": text,
        "truncated": truncated,
    }
