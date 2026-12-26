# v1.0.2

Patch. `mypy --strict` accepts the default chat kind. `POST /tasks` still defaults to experiment.

```text
d2d deploy service research <host> <user> <path> [basepath]
```

On `mac`, systemd is skipped. After the files land, `start-argentum` starts the host, or bounces it when it is already running.

## Tests

```bash
python releases/v1.0.2/tests/start_test.py
```
