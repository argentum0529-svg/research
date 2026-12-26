"""Start skill jobs without blocking the HTTP request."""

from __future__ import annotations

import os
import threading

from core.config import Settings
from core.db import connect
from core.experiment_job import run_skill_job


def start_experiment_job(settings: Settings, experiment_id: str) -> None:
    if os.environ.get("RESEARCH_SYNC_JOBS") == "1":
        conn = connect(settings.db_path)
        try:
            run_skill_job(conn, settings, experiment_id)
        finally:
            conn.close()
        return

    def _target() -> None:
        conn = connect(settings.db_path)
        try:
            run_skill_job(conn, settings, experiment_id)
        finally:
            conn.close()

    threading.Thread(target=_target, name=f"experiment-{experiment_id}", daemon=True).start()
