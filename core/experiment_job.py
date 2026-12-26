"""Run one skill job and store questions or completion on the experiment."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from core.agents import AgentsError, skill_output, start_skill_run, wait_for_run
from core.config import Settings
from core.db import add_message, get_experiment, get_task, update_experiment
from core.executor import ExecutorError, upload_ready_build
from core.logging import get_logger
from core.pack import write_chat_md


def _questions_text(questions: list[object]) -> str:
    lines = [str(item).strip() for item in questions if str(item).strip()]
    if not lines:
        return "I need a few details before I can design this experiment."
    numbered = [f"{index}. {line}" for index, line in enumerate(lines, start=1)]
    return "I need a few details before I can design this experiment:\n\n" + "\n".join(numbered)


def run_skill_job(
    conn: sqlite3.Connection,
    settings: Settings,
    experiment_id: str,
) -> None:
    experiment = get_experiment(conn, experiment_id)
    if experiment is None:
        return
    folder = Path(experiment["folder"])
    if not folder.is_absolute():
        folder = (settings.root / folder).resolve()
    else:
        folder = folder.resolve()
    try:
        update_experiment(conn, experiment_id, status="running", clear_error=True)
        run_id = start_skill_run(settings, str(folder))
        update_experiment(conn, experiment_id, run_id=run_id)
        snapshot = wait_for_run(settings, run_id)
        if snapshot.get("status") != "ok":
            raise AgentsError(str(snapshot.get("error") or "skill run failed"))
        output = skill_output(snapshot)
        phase = str(output.get("phase") or "")
        raw_questions = output.get("questions")
        questions: list[object] = list(raw_questions) if isinstance(raw_questions, list) else []
        understanding = str(output.get("understanding") or "")
        if phase == "asking" or questions:
            text = _questions_text(questions)
            add_message(conn, experiment["task_id"], text, "assistant")
            task = get_task(conn, experiment["task_id"])
            if task is not None:
                write_chat_md(folder, task["messages"])
            update_experiment(
                conn,
                experiment_id,
                status="asking",
                understanding=understanding,
            )
            return
        if phase != "ready":
            raise AgentsError("skill run did not return asking or ready")
        update_experiment(
            conn,
            experiment_id,
            status="ready",
            understanding=understanding,
        )
        try:
            uploaded = upload_ready_build(settings, experiment_id, folder)
            update_experiment(
                conn,
                experiment_id,
                executor_build_id=str(uploaded["build_id"]),
                executor_state="stored",
                clear_error=True,
            )
        except ExecutorError as exc:
            get_logger().error("experiment %s executor upload failed: %s", experiment_id, exc)
            update_experiment(conn, experiment_id, status="ready", error=str(exc))
    except Exception as exc:
        get_logger().error("experiment %s failed: %s", experiment_id, exc)
        update_experiment(conn, experiment_id, status="failed", error=str(exc))
