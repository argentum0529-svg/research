# v1.1.0

When an experiment becomes ready, research zips `out/` and uploads it to executor. After the DAG finishes, research unpacks the optional executor callback into that same `out/`.

```text
d2d deploy service research <host> <user> <path> [basepath]
```

On `mac`, systemd is skipped. After the files land, `start-argentum` starts the host, or bounces it when it is already running.

## Added

- `EXECUTOR_URL` and `RESEARCH_CALLBACK_URL`.
- Experiment rows store `executor_build_id`, `executor_job_id`, and `executor_state`.
- `POST /callbacks/executor` accepts `executor.callback/v1`.
- Upload failure keeps the experiment `ready` and records the error. Execute is still a click in the DAG tab.

## Unchanged

- The skill agent still receives the absolute `experiment_path`.

## Tests

```bash
python releases/v1.0.0/tests/start_test.py
python releases/v1.0.1/tests/start_test.py
python releases/v1.0.2/tests/start_test.py
python releases/v1.1.0/tests/start_test.py
```
