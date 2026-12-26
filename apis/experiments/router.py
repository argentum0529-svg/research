"""Create experiments, collect answers, and expose pack files plus traces."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from core.agents import AgentsError, get_run
from core.console import ConsoleError, fetch_catalog
from core.db import (
    add_user_message,
    create_experiment,
    get_experiment,
    get_task,
    latest_experiment_for_task,
    list_experiments,
    update_experiment,
)
from core.files import ExperimentPathError, list_tree, read_experiment_file
from core.jobs import start_experiment_job
from core.logging import get_logger
from core.pack import PackError, build_experiment_folder, experiment_folder_name, write_chat_md

router = APIRouter()


class CreateExperimentRequest(BaseModel):
    task_id: str = Field(min_length=1)


class AnswerRequest(BaseModel):
    content: str = Field(min_length=1)


def _db(request: Request) -> Any:
    return request.app.state.db


def _settings(request: Request) -> Any:
    return request.app.state.settings


def _experiment_or_404(request: Request, experiment_id: str) -> dict[str, Any]:
    experiment = get_experiment(_db(request), experiment_id)
    if experiment is None:
        raise HTTPException(status_code=404, detail="Experiment not found")
    return experiment


def _folder(experiment: dict[str, Any], settings: Any | None = None) -> Path:
    folder = Path(experiment["folder"])
    if folder.is_absolute():
        return folder.resolve()
    root = settings.root if settings is not None else Path.cwd()
    return (root / folder).resolve()


def _merge_run(settings: Any, experiment: dict[str, Any]) -> dict[str, Any]:
    run_id = experiment.get("run_id")
    empty = {
        "experiment_id": experiment["id"],
        "status": experiment["status"],
        "run_id": run_id,
        "tools": [],
        "events": [],
        "steps": [],
        "usage": None,
        "output": None,
        "error": experiment.get("error"),
        "duration_ms": None,
        "trace_ids": [],
    }
    if not run_id:
        return empty
    try:
        outer = get_run(settings, str(run_id))
    except AgentsError as exc:
        empty["error"] = str(exc)
        return empty
    raw_output = outer.get("output")
    output: dict[str, Any] = raw_output if isinstance(raw_output, dict) else {}
    raw_trace_ids = output.get("trace_ids")
    trace_ids: list[Any] = list(raw_trace_ids) if isinstance(raw_trace_ids, list) else []
    if not trace_ids and output.get("run_id"):
        trace_ids = [output.get("run_id")]
    tools: list[Any] = []
    events: list[Any] = []
    steps: list[Any] = []
    usage = outer.get("usage")
    duration = outer.get("duration_ms")
    for trace_id in trace_ids:
        if not isinstance(trace_id, str) or not trace_id:
            continue
        try:
            inner = get_run(settings, trace_id)
        except AgentsError:
            continue
        tools.extend(inner.get("tools") or [])
        events.extend(inner.get("events") or [])
        steps.extend(inner.get("steps") or [])
        if inner.get("usage"):
            usage = inner.get("usage")
    if not tools:
        tools = list(outer.get("tools") or [])
        events = list(outer.get("events") or [])
        steps = list(outer.get("steps") or [])
    return {
        "experiment_id": experiment["id"],
        "status": experiment["status"],
        "run_id": run_id,
        "agent_status": outer.get("status"),
        "tools": tools,
        "events": events,
        "steps": steps,
        "usage": usage,
        "output": output or outer.get("output"),
        "error": experiment.get("error") or outer.get("error"),
        "duration_ms": duration,
        "trace_ids": trace_ids,
        "started_at": outer.get("started_at"),
        "ended_at": outer.get("ended_at"),
    }


@router.post("/experiments")
def post_experiment(request: Request, body: CreateExperimentRequest) -> dict[str, Any]:
    db = _db(request)
    settings = _settings(request)
    task = get_task(db, body.task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.get("kind") == "general":
        raise HTTPException(status_code=409, detail="general chat cannot start an experiment")
    folder = (settings.experiments_dir / experiment_folder_name(task["id"], settings.experiments_dir)).resolve()
    experiment = create_experiment(db, task["id"], str(folder), status="packing")
    try:
        catalog = fetch_catalog(settings)
        build_experiment_folder(
            settings,
            task["id"],
            task["messages"],
            catalog=catalog,
            folder=folder,
        )
    except (PackError, ConsoleError) as exc:
        get_logger().error("experiment %s pack failed: %s", experiment["id"], exc)
        failed = update_experiment(db, experiment["id"], status="failed", error=str(exc))
        return failed or experiment
    except Exception as exc:
        get_logger().error("experiment %s pack failed: %s", experiment["id"], exc)
        failed = update_experiment(db, experiment["id"], status="failed", error=str(exc))
        return failed or experiment
    update_experiment(db, experiment["id"], status="running", clear_error=True)
    start_experiment_job(settings, experiment["id"])
    current = get_experiment(db, experiment["id"])
    return current or experiment


@router.get("/experiments")
def get_experiments(request: Request, task_id: str | None = None) -> list[dict[str, Any]]:
    return list_experiments(_db(request), task_id)


@router.get("/experiments/{experiment_id}")
def get_one_experiment(request: Request, experiment_id: str) -> dict[str, Any]:
    return _experiment_or_404(request, experiment_id)


@router.post("/experiments/{experiment_id}/answers")
def post_answer(request: Request, experiment_id: str, body: AnswerRequest) -> dict[str, Any]:
    db = _db(request)
    settings = _settings(request)
    experiment = _experiment_or_404(request, experiment_id)
    if experiment["status"] != "asking":
        raise HTTPException(status_code=409, detail="experiment is not waiting for an answer")
    content = body.content.strip()
    if content == "":
        raise HTTPException(status_code=422, detail="content is empty")
    message = add_user_message(db, experiment["task_id"], content)
    if message is None:
        raise HTTPException(status_code=404, detail="Task not found")
    task = get_task(db, experiment["task_id"])
    if task is not None:
        write_chat_md(_folder(experiment, settings), task["messages"])
    update_experiment(db, experiment_id, status="running", clear_error=True)
    start_experiment_job(settings, experiment_id)
    current = get_experiment(db, experiment_id)
    return {"experiment": current, "message": message}


@router.get("/experiments/{experiment_id}/tree")
def get_tree(
    request: Request,
    experiment_id: str,
    path: str = Query(default=""),
) -> dict[str, Any]:
    experiment = _experiment_or_404(request, experiment_id)
    folder = _folder(experiment, _settings(request))
    if not folder.is_dir():
        raise HTTPException(status_code=404, detail="Experiment folder not found")
    try:
        nodes = list_tree(folder, path)
    except ExperimentPathError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"path": path, "nodes": nodes}


@router.get("/experiments/{experiment_id}/file")
def get_file(request: Request, experiment_id: str, path: str = Query(min_length=1)) -> dict[str, Any]:
    experiment = _experiment_or_404(request, experiment_id)
    folder = _folder(experiment, _settings(request))
    try:
        return read_experiment_file(folder, path)
    except ExperimentPathError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="File not found") from exc


@router.get("/experiments/{experiment_id}/run")
def get_experiment_run(request: Request, experiment_id: str) -> dict[str, Any]:
    experiment = _experiment_or_404(request, experiment_id)
    return _merge_run(_settings(request), experiment)


@router.get("/experiments/{experiment_id}/events")
async def stream_experiment_events(request: Request, experiment_id: str) -> StreamingResponse:
    experiment = _experiment_or_404(request, experiment_id)
    settings = _settings(request)

    async def generate() -> AsyncIterator[str]:
        last = ""
        while True:
            current = get_experiment(_db(request), experiment_id) or experiment
            snapshot = _merge_run(settings, current)
            payload = json.dumps(snapshot, default=str)
            if payload != last:
                yield f"data: {payload}\n\n"
                last = payload
            if current.get("status") not in {"packing", "running"}:
                break
            await asyncio.sleep(0.5)

    return StreamingResponse(generate(), media_type="text/event-stream")


@router.get("/tasks/{task_id}/experiment")
def get_task_experiment(request: Request, task_id: str) -> dict[str, Any]:
    task = get_task(_db(request), task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    experiment = latest_experiment_for_task(_db(request), task_id)
    if experiment is None:
        raise HTTPException(status_code=404, detail="Experiment not found")
    return experiment
