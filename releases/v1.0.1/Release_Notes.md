# v1.0.1

Patch. Experiment folders are stored and sent to agents as absolute paths, so a relative `EXPERIMENTS_DIR=runs` no longer fails the skill run. New chats default to experiment authoring. A general chat calls the agents host for a normal question-answer reply.

```text
d2d deploy service research <host> <user> <path> [basepath]
```

On `mac`, systemd is skipped. After the files land, `start-argentum` starts the host, or bounces it when it is already running.

## Tests

```bash
python releases/v1.0.1/tests/start_test.py
```
