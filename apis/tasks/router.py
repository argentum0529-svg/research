"""Chat tasks. A task is one conversation thread."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from core.db import DEFAULT_TITLE, add_user_message, create_task, delete_task, get_task, list_tasks
from core.logging import get_logger

router = APIRouter()


class CreateTaskRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)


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
    created_at: str
    updated_at: str


class TaskDetailOut(TaskOut):
    messages: list[MessageOut]


def _db(request: Request) -> Any:
    return request.app.state.db


@router.post("/tasks", response_model=TaskDetailOut)
def post_task(request: Request, body: CreateTaskRequest | None = None) -> dict[str, Any]:
    title = DEFAULT_TITLE
    if body is not None and body.title is not None and body.title.strip() != "":
        title = body.title.strip()
    task = create_task(_db(request), title)
    get_logger().info("created task %s", task["id"])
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


@router.post("/tasks/{task_id}/messages", response_model=MessageOut)
def post_message(request: Request, task_id: str, body: MessageRequest) -> dict[str, Any]:
    content = body.content.strip()
    if content == "":
        raise HTTPException(status_code=422, detail="content is empty")
    get_logger().info("task %s prompt: %s", task_id, content)
    message = add_user_message(_db(request), task_id, content)
    if message is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return message


@router.delete("/tasks/{task_id}", status_code=204)
def remove_task(request: Request, task_id: str) -> None:
    deleted = delete_task(_db(request), task_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Task not found")
    get_logger().info("deleted task %s", task_id)
