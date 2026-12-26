# Argentum Research

Local FastAPI host for research chats and experiment authoring. A task is one conversation thread. New chats default to `kind: experiment`. `kind: general` calls the agents host for a normal question-answer reply. Experiment questions are stored as assistant messages on that same chat.

## Prerequisites

- Python 3.11+
- console2 on `127.0.0.1:8000` with a public or admin user
- agents on `127.0.0.1:8790`
- `git` on PATH, with credentials for private feed remotes

## Local setup

```bash
cd /Volumes/argentum/Argentum-live/research
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
.venv/bin/python main.py
```

The process listens on `127.0.0.1:8791`. Chats are stored in `data/research.sqlite`. Experiment folders are written under `runs/`.

## Chat

```bash
curl -s http://127.0.0.1:8791/health

curl -s -X POST http://127.0.0.1:8791/tasks \
  -H 'Content-Type: application/json' \
  -d '{"kind":"experiment"}'

curl -s -X POST http://127.0.0.1:8791/tasks/<task_id>/messages \
  -H 'Content-Type: application/json' \
  -d '{"content":"Look at HAL momentum after the open"}'

curl -s -X PATCH http://127.0.0.1:8791/tasks/<task_id> \
  -H 'Content-Type: application/json' \
  -d '{"kind":"general"}'
```

`kind` defaults to `experiment`. Switch kind only before the first message. A general chat `POST /tasks/{task_id}/messages` stores the prompt, calls agents `POST /run`, and stores the assistant reply.

## Experiments

`POST /experiments` packs one folder for that chat, clones each unique feed `git_url`, and starts the skill agent. The agent asks questions until it understands the experiment. Only then does it write scripts, `dag-config.yaml`, and `out/outputs/report.html`. When status becomes `ready`, research zips `out/` and POSTs it to executor `POST /builds` with callback URL `RESEARCH_CALLBACK_URL`. Execute still happens from the DAG tab. After the job finishes, executor POSTs `executor.callback/v1` to `POST /callbacks/executor`, and research unpacks the zip into that experiment `out/`.

```text
runs/experiment-<taskid>/
  skill.md
  chat.md
  resources/feeds.json
  resources/hosts.json
  resources/feeds/<name>/
  executor/SKILL.md
  executor/reference.md
  out/
```

A second Add on the same chat creates `experiment-<taskid>-2` if the first folder exists. Catalog JSON has no secret values and no `env_sealed`. Live machine status is not packed; the agent calls `GET /resources/machine-health/` through the existing MCP.

```bash
curl -s -X POST http://127.0.0.1:8791/experiments \
  -H 'Content-Type: application/json' \
  -d '{"task_id":"<task_id>"}'

curl -s http://127.0.0.1:8791/experiments/<experiment_id>

curl -s -X POST http://127.0.0.1:8791/experiments/<experiment_id>/answers \
  -H 'Content-Type: application/json' \
  -d '{"content":"Use HAL from 2024-01-01 to 2024-03-31"}'

curl -s http://127.0.0.1:8791/experiments/<experiment_id>/tree

curl -s 'http://127.0.0.1:8791/experiments/<experiment_id>/file?path=skill.md'

curl -s http://127.0.0.1:8791/experiments/<experiment_id>/run
```

Status moves `packing` → `running` → `asking` or `ready`, or `failed` if clone or the agent fails. While status is `asking`, answer in the same chat with `POST /experiments/{id}/answers`. The common skill is `skills/experiment-author/skill.md`.

The simulator UI Research tab talks to this host. Set Research URL to `http://127.0.0.1:8791`.

## Deploy

```text
d2d deploy service research <host> <user> <path> [basepath]
```

The install lands at `<basepath>/research/`. On `mac`, systemd is skipped. After the files land, run `start-argentum`.

## Tests

```bash
.venv/bin/pytest
python releases/v1.0.2/tests/start_test.py
python releases/v1.1.0/tests/start_test.py
```

## Environment

| Variable | Required | Default |
|---|---|---|
| `RESEARCH_HOST` | No | `127.0.0.1` |
| `RESEARCH_PORT` | No | `8791` |
| `RESEARCH_DB` | No | `data/research.sqlite` |
| `EXPERIMENTS_DIR` | No | `runs` |
| `CONSOLE_URL` | No | `http://127.0.0.1:8000` |
| `CONSOLE_USERNAME` | No | `public` |
| `CONSOLE_PASSWORD` | No | `public` |
| `AGENTS_URL` | No | `http://127.0.0.1:8790` |
| `EXECUTOR_SKILL_DIR` | No | `../executor/.cursor/skills/executor-builds` |
| `EXECUTOR_URL` | No | `http://127.0.0.1:8796` |
| `RESEARCH_CALLBACK_URL` | No | `http://127.0.0.1:8791/callbacks/executor` |
