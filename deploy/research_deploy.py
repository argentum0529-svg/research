"""Install research on one host. Host mac is this Mac and stays local."""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from deploy.utils.utility import (
    Failed,
    checked,
    ensure_env,
    ensure_reachability,
    ensure_venv,
    error,
    fail,
    info,
    is_mac,
    is_remote,
    project_path,
    source_root,
    ssh,
    write_env,
)

_EXCLUDES = (
    ".git",
    "__pycache__",
    "*.pyc",
    "deploy/.cache",
    ".venv",
    ".env",
    ".env.*",
    "data",
    "logs",
    "runs",
)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 3:
        error("usage: research_deploy.py <hostname> <user> <basepath>")
        return 2
    host, user, basepath = args[0], args[1], args[2]
    try:
        _deploy(host, user, basepath)
    except Failed:
        return 1
    except KeyboardInterrupt:
        error("aborted")
        return 1
    return 0


def _deploy(host: str, user: str, basepath: str) -> None:
    source = source_root()
    project = project_path(basepath)
    ensure_reachability(host, user)
    values = ensure_env(host, user, project, source)
    _sync(host, user, source, project)
    write_env(host, user, project, values)
    ensure_venv(host, user, project)
    _mkdir(host, user, project)
    _install_unit(host, user, project)
    info(f"research installed for {user} on {host}")


def _sync(host: str, user: str, source: Path, project: Path) -> None:
    src = source.resolve()
    if not is_remote(host, user) and src == project.resolve():
        info("files already at destination")
        return
    command = ["rsync", "-a", "--include", ".env.example"]
    for item in _EXCLUDES:
        command.extend(["--exclude", item])
    command.append(f"{src}/")
    if is_remote(host, user):
        checked(
            ssh(user, host, f"mkdir -p {shlex.quote(str(project))}"),
            f"cannot create {project}",
        )
        command.append(f"{user}@{host}:{project}/")
    else:
        project.mkdir(parents=True, exist_ok=True)
        command.append(f"{project.resolve()}/")
    checked(
        subprocess.run(command, capture_output=True, text=True, check=False),
        "rsync failed",
    )


def _mkdir(host: str, user: str, project: Path) -> None:
    for name in ("logs", "data", "runs"):
        path = project / name
        if is_remote(host, user):
            checked(
                ssh(user, host, "mkdir -p " + shlex.quote(str(path))),
                f"could not create {name}",
            )
            continue
        path.mkdir(parents=True, exist_ok=True)


def _install_unit(host: str, user: str, project: Path) -> None:
    if is_mac(host):
        info("systemd unit skipped on mac")
        return
    template = (source_root() / "deploy" / "research.service").read_text()
    if "__PROJECT__" not in template:
        fail("deploy/research.service is missing __PROJECT__")
    unit = template.replace("__PROJECT__", str(project))
    if is_remote(host, user):
        _install_unit_remote(host, user, unit)
        return
    _install_unit_local(user, unit)


def _install_unit_local(user: str, unit: str) -> None:
    home = _home()
    path = home / ".config" / "systemd" / "user" / "research.service"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(unit)
    runtime = f"/run/user/{os.getuid()}"
    env = os.environ.copy()
    env["XDG_RUNTIME_DIR"] = runtime
    env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={runtime}/bus"
    for command in (
        ["loginctl", "enable-linger", user],
        ["systemctl", "--user", "daemon-reload"],
        ["systemctl", "--user", "enable", "research"],
        ["systemctl", "--user", "restart", "research"],
    ):
        checked(
            subprocess.run(command, capture_output=True, text=True, check=False, env=env),
            "could not install the user unit",
        )


def root_commands(host: str, user: str) -> None:
    command = "loginctl enable-linger " + shlex.quote(user)
    checked(
        subprocess.run(
            [
                "ssh",
                "-o",
                "BatchMode=yes",
                "-o",
                "ConnectTimeout=5",
                f"{host}-root",
                command,
            ],
            capture_output=True,
            text=True,
            check=False,
        ),
        "could not enable linger",
    )


def _install_unit_remote(host: str, user: str, unit: str) -> None:
    write_unit = """set -eu
mkdir -p "$HOME/.config/systemd/user"
cat > "$HOME/.config/systemd/user/research.service"
chmod 644 "$HOME/.config/systemd/user/research.service"
"""
    checked(ssh(user, host, write_unit, unit), "could not install the user unit")
    root_commands(host, user)
    start_unit = """set -eu
uid=$(id -u)
export XDG_RUNTIME_DIR=/run/user/$uid
export DBUS_SESSION_BUS_ADDRESS=unix:path=$XDG_RUNTIME_DIR/bus
systemctl --user daemon-reload
systemctl --user enable research
systemctl --user restart research
"""
    checked(ssh(user, host, start_unit), "could not start the user unit")


def _home() -> Path:
    raw = os.environ.get("HOME")
    if raw:
        return Path(raw).expanduser()
    return Path.home()


if __name__ == "__main__":
    raise SystemExit(main())
