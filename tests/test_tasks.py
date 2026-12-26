"""Health, tasks, and stored chat messages."""

from __future__ import annotations

from fastapi.testclient import TestClient

import main


def test_health() -> None:
    with TestClient(main.app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_create_list_get_task() -> None:
    with TestClient(main.app) as client:
        created = client.post("/tasks", json={})
        assert created.status_code == 200
        task = created.json()
        assert task["title"] == "New chat"
        assert task["messages"] == []

        listed = client.get("/tasks")
        assert listed.status_code == 200
        ids = [row["id"] for row in listed.json()]
        assert task["id"] in ids

        detail = client.get(f"/tasks/{task['id']}")
        assert detail.status_code == 200
        assert detail.json()["id"] == task["id"]
        assert detail.json()["messages"] == []


def test_store_user_message_and_rename_default_title() -> None:
    with TestClient(main.app) as client:
        task_id = client.post("/tasks", json={}).json()["id"]
        posted = client.post(
            f"/tasks/{task_id}/messages",
            json={"content": "  Look at HAL momentum after the open  "},
        )
        assert posted.status_code == 200
        message = posted.json()
        assert message["task_id"] == task_id
        assert message["role"] == "user"
        assert message["content"] == "Look at HAL momentum after the open"

        detail = client.get(f"/tasks/{task_id}").json()
        assert detail["title"] == "Look at HAL momentum after the open"
        assert len(detail["messages"]) == 1
        assert detail["messages"][0]["id"] == message["id"]
        assert all(row["role"] == "user" for row in detail["messages"])


def test_unknown_task_is_404() -> None:
    with TestClient(main.app) as client:
        missing = "00000000-0000-0000-0000-000000000000"
        assert client.get(f"/tasks/{missing}").status_code == 404
        posted = client.post(f"/tasks/{missing}/messages", json={"content": "hello"})
        assert posted.status_code == 404


def test_empty_content_is_rejected() -> None:
    with TestClient(main.app) as client:
        task_id = client.post("/tasks", json={}).json()["id"]
        assert client.post(f"/tasks/{task_id}/messages", json={"content": ""}).status_code == 422
        assert client.post(f"/tasks/{task_id}/messages", json={"content": "   "}).status_code == 422


def test_delete_task_removes_chat_and_messages() -> None:
    with TestClient(main.app) as client:
        task_id = client.post("/tasks", json={}).json()["id"]
        client.post(f"/tasks/{task_id}/messages", json={"content": "keep until delete"})
        deleted = client.delete(f"/tasks/{task_id}")
        assert deleted.status_code == 204
        assert client.get(f"/tasks/{task_id}").status_code == 404
        ids = [row["id"] for row in client.get("/tasks").json()]
        assert task_id not in ids
        missing = client.delete("/tasks/00000000-0000-0000-0000-000000000000")
        assert missing.status_code == 404
