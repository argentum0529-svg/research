"""Receive executor.callback/v1 and unpack the finished build into out/."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile

from core.config import Settings
from core.db import get_experiment, update_experiment
from core.executor import ExecutorError, unpack_callback_zip
from core.logging import get_logger

router = APIRouter()

CONTRACT = "executor.callback/v1"


def _db(request: Request) -> Any:
    return request.app.state.db


def _settings(request: Request) -> Settings:
    settings = request.app.state.settings
    if not isinstance(settings, Settings):
        raise HTTPException(status_code=500, detail="settings missing")
    return settings


def _folder(experiment: dict[str, Any], settings: Settings) -> Path:
    folder = Path(experiment["folder"])
    if folder.is_absolute():
        return folder.resolve()
    return (settings.root / folder).resolve()


@router.post("/callbacks/executor")
async def executor_callback(
    request: Request,
    contract: str = Form(...),
    build_id: str = Form(...),
    job_id: str = Form(...),
    state: str = Form(...),
    source: str = Form(default="{}"),
    archive: UploadFile = File(...),
) -> dict[str, str]:
    if contract != CONTRACT:
        raise HTTPException(status_code=400, detail="contract must be executor.callback/v1")
    try:
        parsed = json.loads(source) if source else {}
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="source must be JSON") from exc
    if not isinstance(parsed, dict):
        raise HTTPException(status_code=400, detail="source must be a JSON object")
    experiment_id = parsed.get("experiment_id")
    if not isinstance(experiment_id, str) or experiment_id.strip() == "":
        raise HTTPException(status_code=400, detail="source.experiment_id is required")
    experiment = get_experiment(_db(request), experiment_id)
    if experiment is None:
        raise HTTPException(status_code=404, detail="Experiment not found")
    stored_build = experiment.get("executor_build_id")
    if stored_build and stored_build != build_id:
        raise HTTPException(status_code=409, detail="build_id does not match experiment")
    payload = await archive.read()
    try:
        unpack_callback_zip(_folder(experiment, _settings(request)), payload)
    except ExecutorError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    update_experiment(
        _db(request),
        experiment_id,
        executor_build_id=build_id,
        executor_job_id=job_id,
        executor_state=state,
    )
    get_logger().info(
        "callback unpacked experiment %s job %s state %s",
        experiment_id,
        job_id,
        state,
    )
    return {"status": "ok", "experiment_id": experiment_id, "job_id": job_id}
