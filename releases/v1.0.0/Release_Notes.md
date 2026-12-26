# v1.0.0

First release. `main.py` serves research chats and experiment authoring on `127.0.0.1:8791`. `POST /experiments` packs one folder, clones feed repos, and starts the skill agent. The agent asks questions until the experiment is clear, then writes only under `out/`.

```text
d2d deploy service research <host> <user> <path> [basepath]
```

On `mac`, systemd is skipped. After the files land, `start-argentum` starts the host, or bounces it when it is already running.

## Tests

```bash
python releases/v1.0.0/tests/start_test.py
```
