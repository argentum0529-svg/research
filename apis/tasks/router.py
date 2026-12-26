"""Chat tasks. A task is one conversation thread."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from core.agents import AgentsError, chat_prompt, run_chat
from core.db import (
    DEFAULT_KIND,
    DEFAULT_TITLE,
    add_message,
    add_user_message,
    create_task,
    delete_task,
    get_task,
    list_tasks,
    set_task_kind,
)
from core.logging import get_logger

router = APIRouter()

ChatKind = Literal["experiment", "general"]


class CreateTaskRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    kind: ChatKind = DEFAULT_KIND


class UpdateTaskRequest(BaseModel):
    kind: ChatKind


class MessageRequest(BaseModel):
    content: str = Field(min_length=1)


class MessageOut(BaseModel):
    id: str
    task_id: str
    role: str
    content: str
    created_at: str


class TaskOut(BaseModel):
    id: str
    title: str
    kind: ChatKind
    created_at: str
    updated_at: str


class TaskDetailOut(TaskOut):
    messages: list[MessageOut]


def _db(request: Request) -> Any:
    return request.app.state.db


def _settings(request: Request) -> Any:
    return request.app.state.settings


@router.post("/tasks", response_model=TaskDetailOut)
def post_task(request: Request, body: CreateTaskRequest | None = None) -> dict[str, Any]:
    title = DEFAULT_TITLE
    kind = DEFAULT_KIND
    if body is not None:
        if body.title is not None and body.title.strip() != "":
            title = body.title.strip()
        kind = body.kind
    task = create_task(_db(request), title, kind)
    get_logger().info("created task %s kind %s", task["id"], task["kind"])
    return task


@router.get("/tasks", response_model=list[TaskOut])
def get_tasks(request: Request) -> list[dict[str, Any]]:
    return list_tasks(_db(request))


@router.get("/tasks/{task_id}", response_model=TaskDetailOut)
def get_one_task(request: Request, task_id: str) -> dict[str, Any]:
    task = get_task(_db(request), task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@router.patch("/tasks/{task_id}", response_model=TaskDetailOut)
def patch_task(request: Request, task_id: str, body: UpdateTaskRequest) -> dict[str, Any]:
    try:
        task = set_task_kind(_db(request), task_id, body.kind)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    get_logger().info("task %s kind %s", task_id, body.kind)
    return task


@router.post("/tasks/{task_id}/messages", response_model=MessageOut)
def post_message(request: Request, task_id: str, body: MessageRequest) -> dict[str, Any]:
    content = body.content.strip()
    if content == "":
        raise HTTPException(status_code=422, detail="content is empty")
    db = _db(request)
    task = get_task(db, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    get_logger().info("task %s prompt: %s", task_id, content)
    message = add_user_message(db, task_id, content)
    if message is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.get("kind") != "general":
        return message
    detail = get_task(db, task_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Task not found")
    try:
        reply = run_chat(_settings(request), chat_prompt(detail["messages"]))
    except AgentsError as exc:
        get_logger().error("task %s chat failed: %s", task_id, exc)
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    stored = add_message(db, task_id, reply, "assistant")
    if stored is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return message


@router.delete("/tasks/{task_id}", status_code=204)
def remove_task(request: Request, task_id: str) -> None:
    deleted = delete_task(_db(request), task_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Task not found")
    get_logger().info("deleted task %s", task_id)
