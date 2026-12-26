"""Zip a ready experiment out/ folder and upload it to executor."""

from __future__ import annotations

import io
import json
import os
import zipfile
from pathlib import Path
from typing import Any

import httpx

from core.config import Settings

_SKIP = {".git", "__pycache__", ".venv"}


class ExecutorError(RuntimeError):
    """Executor could not store the ready DAG."""


def zip_out_folder(folder: Path) -> bytes:
    out = folder / "out"
    if not out.is_dir():
        raise ExecutorError("experiment out/ is missing")
    if not (out / "dag-config.yaml").is_file():
        raise ExecutorError("experiment out/ is missing dag-config.yaml")
    buffer = io.BytesIO()
    root = out.resolve()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as zipped:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [name for name in dirnames if name not in _SKIP]
            for name in filenames:
                path = Path(dirpath) / name
                rel = path.relative_to(root).as_posix()
                zipped.write(path, rel)
    return buffer.getvalue()


def upload_ready_build(
    settings: Settings,
    experiment_id: str,
    folder: Path,
) -> dict[str, Any]:
    archive = zip_out_folder(folder)
    source = json.dumps({"project": "research", "experiment_id": experiment_id})
    try:
        response = httpx.post(
            f"{settings.executor_url}/builds",
            data={
                "callback_url": settings.callback_url,
                "source": source,
            },
            files={"archive": ("build.zip", archive, "application/zip")},
            timeout=30.0,
        )
    except httpx.HTTPError as exc:
        raise ExecutorError(f"executor upload failed: {exc}") from exc
    if response.status_code not in {200, 201}:
        raise ExecutorError(f"executor upload failed: {response.status_code} {response.text}")
    payload = response.json()
    if not isinstance(payload, dict) or not isinstance(payload.get("build_id"), str):
        raise ExecutorError("executor upload response missing build_id")
    return payload


def unpack_callback_zip(folder: Path, archive: bytes) -> None:
    out = (folder / "out").resolve()
    out.mkdir(parents=True, exist_ok=True)
    try:
        zipped = zipfile.ZipFile(io.BytesIO(archive))
    except zipfile.BadZipFile as exc:
        raise ExecutorError("callback archive is not a zip file") from exc
    with zipped:
        for info in zipped.infolist():
            name = info.filename.replace("\\", "/")
            if name.endswith("/"):
                continue
            if name.startswith("/") or name.startswith("~"):
                raise ExecutorError(f"zip path must be relative: {info.filename}")
            parts = Path(name).parts
            if any(part in {"", ".", ".."} for part in parts):
                raise ExecutorError(f"zip path must not contain . or ..: {info.filename}")
            target = (out / name).resolve()
            if target != out and out not in target.parents:
                raise ExecutorError(f"zip path escapes out/: {info.filename}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zipped.open(info) as src, target.open("wb") as dest:
                dest.write(src.read())
