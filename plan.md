# Experiment skill plan

This is the working plan for adding experiments. Read this file for every change.

## Why console2 backend does not change

The first draft changed console2 because the skill was going to be a new Resources catalog type, next to feeds and machines. The catalog today only stores `feed` and `host`. A `skill` type would have needed a model, migration, API, and a Skills tab.

That is no longer the design. The common experiment skill lives in the research repo as a file. Research copies it into each experiment folder. Feeds, hosts, and machine-health already exist. Research reads those existing console2 APIs. Agents already call machine-health through the existing MCP.

console2 backend: no edits.
simulator_ui Resources tab: no edits.

## What you get

You chat in Research and click **Add experiment**. Research builds one folder for that chat, copies the common skill, writes the chat, writes catalog JSON, and clones the feed repos.

The skill agent then talks to you in that same chat. It asks questions until it understands the experiment. Only after that does it write:

1. Node scripts
2. DAG nodes and `dag-config.yaml`
3. An HTML report template

The agent does **not** write findings, numbers, or conclusions. The HTML explains the experiment and the methodology, and it is wired to the files the DAG will produce. After you later run `out/` on executor, you open the HTML and see the tables, graphs, and other result files. You study those results yourself.

This slice authors only. Research does not call executor `POST /jobs`.

## Flow

1. You chat in Research.
2. You click **Add experiment** on that chat.
3. Research logs into console2 with a public or admin user and reads `GET /resources/?type=feed` and `GET /resources/?type=host`. The agent role cannot list the catalog, so research writes the JSON. The agent never lists the catalog.
4. Research clones each unique feed `git_url` into `resources/feeds/`.
5. Research copies `skills/experiment-author/skill.md` to the experiment folder, writes `chat.md`, copies executor authoring docs, and creates empty `out/`.
6. Research starts the skill agent with `POST /runs` `kind: skill`.
7. The agent reads the folder. If anything required is unclear, it returns questions and writes nothing under `out/`. Research stores those questions as assistant messages on the chat. Status is `asking`.
8. You answer in the same chat. Research appends the answers to `chat.md` and starts the skill agent again.
9. Steps 7 and 8 repeat until the agent understands the experiment.
10. The agent then writes scripts, DAG nodes, and the HTML template into `out/`. Status is `ready`.
11. You later pass `out/` to executor. The DAG writes result files. The HTML reads those files and shows tables and graphs.

```mermaid
flowchart TD
  Chat[ResearchChat]
  Create[AddExperiment]
  Pack[BuildExperimentFolder]
  Agent[SkillAgent]
  Ask[AskUserQuestions]
  Answer[UserAnswers]
  Author[WriteScriptsDagHtml]
  Later[YouRunExecutorLater]
  Html[OpenHtmlSeeResults]

  Chat --> Create
  Create --> Pack
  Pack --> Agent
  Agent --> Ask
  Ask --> Answer
  Answer --> Agent
  Agent --> Author
  Author --> Later
  Later --> Html
```

## Experiment folder

```text
research/runs/experiment-<taskid>/
  skill.md
  chat.md
  resources/
    feeds.json
    hosts.json
    feeds/
      <name>/
  executor/
    SKILL.md
    reference.md
  out/
    dag-config.yaml
    inputs/
    nodes/
    outputs/
      report.html
```

- `skill.md`: copy of `research/skills/experiment-author/skill.md` at create time
- `chat.md`: the research chat, including later agent questions and your answers
- `feeds.json` / `hosts.json`: catalog JSON, with no secret values and no decrypted env
- `resources/feeds/<name>/`: git checkout. Research clones. The agent does not. One clone per unique `git_url`. The commit SHA is recorded in `feeds.json`
- `executor/`: copy of executor authoring docs so the agent knows `dag-config.yaml` layout
- `out/`: empty until the agent understands the experiment; then the agent writes the build here

If clone fails or `git_url` is missing, the experiment is `failed` and the agent is not started. There is no `health.json`. Live machine status comes from the existing MCP at run time.

A second Add on the same chat creates `experiment-<taskid>-2` if the first folder exists.

## Agent questions

The agent must be allowed to ask you questions. It must not create scripts, DAG nodes, or HTML until it understands the experiment.

Each skill run returns structured output:

```json
{
  "phase": "asking",
  "questions": [
    "Which feed and date range should this experiment use?",
    "What comparison or measurement should the report show?"
  ],
  "understanding": ""
}
```

or, when it is ready and has written `out/`:

```json
{
  "phase": "ready",
  "questions": [],
  "understanding": "Short statement of the experiment the agent will implement."
}
```

Rules:

- If `phase` is `asking`, `out/` must stay empty. Research shows the questions in the chat.
- You answer in the Research composer. Research appends `Q:` / `A:` blocks to `chat.md` and starts another skill run.
- The agent may ask follow-up questions after an answer.
- The agent may not skip questions by guessing a missing feed, date range, universe, metric, or report layout.
- Research chat outside an experiment still only stores user prompts. Experiment Q&A is the only place research shows agent messages.

## What the agent writes, and only after it understands

The skill tells the agent to create all of the following under `out/`:

- Relevant node scripts
- `nodes/<id>/config.yaml` for each node
- `dag-config.yaml` with the nodes and dependencies
- `inputs/` files the nodes need
- `outputs/report.html` as a final HTML template

The DAG must produce the files the HTML will read, for example JSON or CSV tables and chart data or image files, and must publish `report.html` as a final.

## HTML report template

The agent writes the template. The agent does not write findings.

The HTML must:

- Explain the experiment in plain language
- Explain the methodology: data, steps, nodes, and what each result file means
- Contain tables and graph slots that load the DAG output files by relative path
- Show a clear empty or pending state if those files are not present yet
- After a later executor run, fill those tables and graphs from the produced files automatically
- Leave interpretation to you. No invented numbers, no “the strategy works”, no filled-in conclusions

When you open `report.html` after a run, you should see every relevant table and graph needed to study the result.

## Agent permissions, enforced in code

- Read: everything under `experiment-<taskid>/`
- Write: only `experiment-<taskid>/out/`, and only in the authoring phase
- No filesystem access outside that folder
- Console: existing `call_console_api` MCP, including `GET /resources/machine-health/`
- Secrets: runtime `.env` and `~/.access_token` are already on the machine or in the container. The agent must not search for them, decrypt them, or write them into `out/`

The current coder uses unrestricted filesystem access. The skill agent will not.

During `asking`, write tools refuse all writes, including `out/`.

## Live machine status

This already exists in agents. No new MCP, and no packed health snapshot.

- `agents/core/mcp.py` attaches `call_console_api`
- `agents/mcp_servers/call_console_api/` logs in as the console agent user
- The allowlist already permits `GET /resources/machine-health/`
- Console returns one row per host: `name`, `status` (`ok` / `degraded` / `unreachable`), `updated_at`, `age_seconds`, and collector `health`
- A host is unreachable when the collector has not posted in 30 seconds
- The MCP cannot list `/resources/`; catalog JSON stays in the folder

## Common skill file

New file: `research/skills/experiment-author/skill.md`

You edit this file to improve the agent. Research copies it into each experiment. The skill tells the agent to:

- Read `chat.md` for the task, including later answers
- Read `resources/feeds.json` and `resources/hosts.json` first
- If a feed needs more detail, read that checkout, starting at `AGENTS.md`, then the matching file under `agents/`
- Use `agents/dag.md` when drafting how this feed runs in a DAG
- Call `call_console_api` with `GET /resources/machine-health/` for live status of each machine
- Read `executor/SKILL.md` and `executor/reference.md` for build-folder layout
- Ask the user questions until the experiment is understood
- Only then create the relevant scripts, add DAG nodes, and write `dag-config.yaml`
- Also create `outputs/report.html` that explains the experiment and methodology and presents result files as tables and graphs
- Not write findings or conclusions
- Read the whole experiment folder and write only in `out/`
- Stay inside the experiment folder
- Keep secrets out of every file

The agents system prompt lists the tools: list, grep, read, write-under-out, shell only inside the jail, and `call_console_api`.

## Research UI

The chat is the place you answer the agent. Experiment questions appear as assistant messages. Your answers appear as user messages.

The experiment debug view stays available:

- **Summary**: status (`asking` / `ready` / `failed`), feed SHAs, duration, tokens, current understanding
- **Context**: `skill.md`, `chat.md`, resource tables, cloned feed tree
- **Timeline**: live readable steps such as `Read resources/feeds.json`, `Called GET /resources/machine-health/`, `Asked 2 questions`, `Wrote out/nodes/load_feed/run.py`, `Wrote out/outputs/report.html`
- **Output**: file tree of `out/`; click to read YAML, scripts, and the HTML template

Copy buttons for the skill, a tool result, or a written file. Clone failures, jail refusals, and tool errors stay on the timeline. Research proxies agents traces so the UI talks only to research.

## Detailed changes

### console2 backend

No changes.

Existing APIs research will call:

- `POST /auth/login/`
- `GET /resources/?type=feed`
- `GET /resources/?type=host`

Existing API the agent will call through MCP:

- `GET /resources/machine-health/`

### simulator_ui Resources

No changes.

### research

Keep storing chat tasks. Experiment Q&A is added on top. Ordinary chat still does not generate a free-form model reply.

New and edited files:

- `skills/experiment-author/skill.md`  
  Common experiment skill. Includes the question loop, scripts, DAG nodes, and HTML template rules. Copied into each experiment folder.

- `core/config.py`  
  Add `CONSOLE_URL`, `CONSOLE_USERNAME`, `CONSOLE_PASSWORD` (public or admin), `AGENTS_URL`, `EXPERIMENTS_DIR` defaulting to `runs/`.

- `.env.example`  
  Document the new env keys.

- `core/db.py`  
  Add `experiments` table: `id`, `task_id`, `status`, `run_id`, `folder`, `understanding`, `error`, `created_at`, `updated_at`. Allow message `role` `assistant` for experiment questions. Keep `tasks` and `messages`.

- `core/console.py` **new**  
  Login to console2 and `GET /resources/?type=feed|host`. Strip secret values before writing JSON. Do not decrypt `env_sealed`.

- `core/pack.py` **new**  
  Create `runs/experiment-<taskid>/`. Write `skill.md`, `chat.md`, `feeds.json`, `hosts.json`. Clone feeds. Copy executor docs from `executor/.cursor/skills/executor-builds/`. Create empty `out/`. Record clone SHAs in `feeds.json`. Fail the experiment if clone fails. Rewrite `chat.md` after each answer.

- `core/agents.py` **new**  
  `POST {AGENTS_URL}/runs` with `kind=skill` and `experiment_path`. Fetch `GET /runs/{run_id}`. Stream `GET /runs/{run_id}/events`. Read structured `phase` / `questions` / `understanding`.

- `apis/experiments/router.py` **new**
  - `POST /experiments` body `{ "task_id": "..." }`  
    Build folder, clone, start agent. Status: `packing` → `asking` or `authoring` → `ready` or `failed`.
  - `POST /experiments/{id}/answers` body `{ "content": "..." }`  
    Store the user answer, update `chat.md`, start the next skill run.
  - `GET /experiments`
  - `GET /experiments/{id}`
  - `GET /experiments/{id}/tree`
  - `GET /experiments/{id}/file?path=`
  - `GET /experiments/{id}/run`
  - `GET /experiments/{id}/events`

- `apis/tasks/router.py`  
  Experiment questions are stored as assistant messages on the same task so the chat thread can show them. Ordinary `POST /tasks/{id}/messages` stays user-only unless the selected chat has an experiment in `asking`, in which case the UI uses `/experiments/{id}/answers`.

- `main.py`  
  Mount the experiments router.

- `.gitignore`  
  Add `runs/`.

- `README.md`  
  Document experiment APIs, question loop, folder layout, and env keys.

- `tests/test_experiments.py` **new**  
  Pack layout with a local git fixture. Clone once per unique URL. Sealed env omitted from JSON. Failed clone does not start the agent. File API refuses `..`. Asking phase stores questions and leaves `out/` empty. Answer starts a second run.

- `tests/conftest.py`  
  Point experiments dir at a temp folder.

`requirements.txt` already has `httpx`. Git clone uses the machine `git` binary and existing credentials for private remotes.

### agents

Keep `/health`, `/run`, and `/coder`. Reuse traces, LiteLLM, `get_model()`, and `console_toolset`. Do not change `mcp_servers/call_console_api/` unless a longer timeout is needed. Default 15s is enough for machine-health.

New and edited files:

- `agents/skill/__init__.py` **new**

- `agents/skill/workspace.py` **new**  
  Validate `experiment_path` is a directory with `skill.md` and `out/`. Helpers that resolve a path and reject anything outside the experiment folder. Write helper rejects anything outside `out/`. Asking-phase helper rejects every write.

- `agents/skill/agent.py` **new**  
  Build the skill agent with `get_model()`. Attach filesystem tools jailed to the experiment folder. Attach existing `console_toolset`. System prompt lists tools and jail rules. Structured output: `phase`, `questions`, `understanding`. User prompt: `Read skill.md and chat.md. If the experiment is not fully clear, ask questions and write nothing. If it is clear, write scripts, DAG nodes, and outputs/report.html under out/. Do not write findings.` Trace with `kind="skill"`.

- `apis/skill/router.py` **new**  
  `POST /skill` body `{ "experiment_path": "/abs/research/runs/experiment-<taskid>" }`. Blocking, traced. Returns `{ model, output, experiment_path }`.

- `apis/runs/router.py`  
  Allow `kind: "skill"` with `experiment_path`. Start the skill job in the background, same pattern as coder.

- `main.py`  
  Mount the skill router.

- `.cursor/rules/agents.mdc`  
  Document the skill agent jail, question phase, and `/skill`.

- `README.md`  
  Document `POST /skill` and `kind: skill`.

- `tests` under the current agents test tree  
  Jail rejects write outside `out/`. Jail rejects read outside the experiment folder. Asking phase rejects writes. MCP toolset is attached. `/run` and `/coder` stay unchanged.

Skill runs use the research experiment folder directly, so `out/` remains after the run. Coder staging cleanup is unchanged.

### simulator_ui Research

- `src/features/research/schemas.ts`  
  Experiment, tree, file, run snapshot, and assistant message schemas.

- `src/features/research/queries.ts`  
  List experiments, load one experiment, tree, file, run snapshot. Follow SSE for events.

- `src/features/research/mutations.ts`  
  `POST /experiments` with `task_id`. `POST /experiments/{id}/answers` when the experiment is `asking`.

- `src/features/research/ResearchPage.tsx`  
  Keep chat. Show assistant question bubbles. **Add experiment** on the selected chat. Composer sends answers while status is `asking`. Open the debug view.

- `src/features/research/ExperimentPanel.tsx` **new**  
  Summary / Context / Timeline / Output tabs.

- `src/features/research/RunTimeline.tsx` **new**  
  Human-readable live tool timeline.

- `src/features/research/ContextBrowser.tsx` **new**  
  Readable skill, chat, resource tables, cloned feed tree.

- `src/features/research/OutTree.tsx` **new**  
  File tree of `out/` and file viewer, including the HTML template.

- `electron/net/research.ts` and IPC if needed  
  Allow the new GET/POST paths and SSE.

Browser check: add an experiment, answer agent questions, watch timeline tool calls, open a context file, open `out/outputs/report.html`.

## Tests to run locally

- research: `.venv/bin/pytest`
- agents: current unit tests, including new skill jail and asking-phase tests
- simulator_ui: schema tests if present
- Browser pass on the Research question loop and experiment debug view

No commit, tag, push, or deploy.

## Out of scope

- console2 backend and Resources UI
- Executor `POST /jobs` and running the DAG
- Agent-written findings, scores, or conclusions
- Result analysis by the agent
- Ordinary research chat that generates free-form model replies
- Agent edits to `skill.md`, `resources/`, or git checkouts
- A new machine-health MCP
- Decrypting feed env into the pack
- Version bumps and release folders unless you ask

## Implementation order

1. Research common skill file, pack, clone, experiment APIs, question loop, agents client, tests
2. Agents jailed skill runner, asking vs authoring, `kind: skill`, tests
3. Research UI question bubbles, debug view, and browser check
