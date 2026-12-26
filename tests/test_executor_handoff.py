"""Zip handoff to executor and callback unpack."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import main
from core.executor import ExecutorError, unpack_callback_zip, zip_out_folder
from tests.test_experiments import _catalog, _git_repo, _ready_snapshot


def _write_out(folder: Path) -> None:
    out = folder / "out"
    (out / "nodes" / "clean").mkdir(parents=True)
    (out / "inputs").mkdir()
    (out / "outputs").mkdir()
    (out / "dag-config.yaml").write_text("apiVersion: executor/v1\n", encoding="utf-8")
    (out / "nodes" / "clean" / "run.py").write_text("print('ok')\n", encoding="utf-8")
    (folder / "skill.md").write_text("skill\n", encoding="utf-8")
    (folder / "chat.md").write_text("chat\n", encoding="utf-8")


def test_zip_contains_only_out_contents(tmp_path: Path) -> None:
    folder = tmp_path / "experiment"
    folder.mkdir()
    _write_out(folder)
    archive = zip_out_folder(folder)
    with zipfile.ZipFile(io.BytesIO(archive)) as zipped:
        names = set(zipped.namelist())
    assert "dag-config.yaml" in names
    assert "nodes/clean/run.py" in names
    assert "skill.md" not in names
    assert "chat.md" not in names
    assert not any(name.startswith("out/") for name in names)


def test_callback_unpack_refuses_parent_path(tmp_path: Path) -> None:
    folder = tmp_path / "experiment"
    folder.mkdir()
    (folder / "out").mkdir()
    bad = io.BytesIO()
    with zipfile.ZipFile(bad, "w") as zipped:
        zipped.writestr("../skill.md", "nope")
    try:
        unpack_callback_zip(folder, bad.getvalue())
        raise AssertionError("expected unpack to refuse parent path")
    except ExecutorError as exc:
        assert ".." in str(exc)


def test_callback_rejects_missing_contract_fields() -> None:
    with TestClient(main.app) as client:
        missing = client.post("/callbacks/executor", data={"build_id": "b"})
        assert missing.status_code == 422


def test_ready_uploads_zip_and_callback_unpacks(tmp_path: Path) -> None:
    repo = _git_repo(tmp_path / "feed-src")
    catalog = _catalog(repo)
    uploaded: dict[str, object] = {}

    def _upload(_settings: object, experiment_id: str, folder: Path) -> dict[str, str]:
        uploaded["experiment_id"] = experiment_id
        uploaded["has_dag"] = (folder / "out" / "dag-config.yaml").is_file()
        return {"build_id": "build-1"}

    with patch("apis.experiments.router.fetch_catalog", return_value=catalog), patch(
        "core.experiment_job.start_skill_run", return_value="outer-1"
    ), patch("core.experiment_job.wait_for_run", return_value=_ready_snapshot()), patch(
        "core.experiment_job.upload_ready_build", side_effect=_upload
    ):
        with TestClient(main.app) as client:
            task_id = client.post("/tasks", json={}).json()["id"]
            client.post(f"/tasks/{task_id}/messages", json={"content": "Study HAL after the open"})
            created = client.post("/experiments", json={"task_id": task_id}).json()
            experiment_id = created["id"]
            folder = Path(created["folder"])
            _write_out(folder)
            # The ready snapshot is applied during POST /experiments because jobs are sync.
            ready = client.get(f"/experiments/{experiment_id}").json()
            assert ready["status"] == "ready"
            assert ready["executor_build_id"] == "build-1"
            assert uploaded["experiment_id"] == experiment_id

            archive = io.BytesIO()
            with zipfile.ZipFile(archive, "w") as zipped:
                zipped.writestr("dag-config.yaml", "apiVersion: executor/v1\n")
                zipped.writestr("outputs/report.html", "<html>done</html>")
            callback = client.post(
                "/callbacks/executor",
                data={
                    "contract": "executor.callback/v1",
                    "build_id": "build-1",
                    "job_id": "job-1",
                    "state": "succeeded",
                    "source": f'{{"project":"research","experiment_id":"{experiment_id}"}}',
                },
                files={"archive": ("build.zip", archive.getvalue(), "application/zip")},
            )
            assert callback.status_code == 200, callback.text
            stored = client.get(f"/experiments/{experiment_id}").json()
            assert stored["executor_job_id"] == "job-1"
            assert stored["executor_state"] == "succeeded"
            report = client.get(
                f"/experiments/{experiment_id}/file",
                params={"path": "out/outputs/report.html"},
            )
            assert report.status_code == 200
            assert "done" in report.json()["content"]
