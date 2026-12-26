"""Reachability, the in-project venv, and the .env prompts for research."""

from __future__ import annotations

import getpass
import re
import shlex
import socket
import subprocess
import sys
from pathlib import Path
from typing import NoReturn

import yaml

_GREEN = "\033[32m"
_YELLOW = "\033[33m"
_RED = "\033[31m"
_RESET = "\033[0m"
_TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
_MAC = frozenset({"mac", "mac.lan"})
_PROBE = """\
import importlib.metadata
import sys
missing = []
for name in sys.argv[1:]:
    try:
        importlib.metadata.distribution(name)
    except importlib.metadata.PackageNotFoundError:
        missing.append(name)
print("\\n".join(missing))
"""


class Failed(Exception):
    pass


def info(message: str) -> None:
    _write(_GREEN, message)


def warn(message: str) -> None:
    _write(_YELLOW, message)


def error(message: str) -> None:
    _write(_RED, message)


def fail(message: str) -> NoReturn:
    error(message)
    raise Failed()


def is_mac(host: str) -> bool:
    return host.casefold() in _MAC


def host_is_here(host: str) -> bool:
    if is_mac(host):
        return True
    return host == socket.gethostname()


def is_remote(host: str, user: str) -> bool:
    if is_mac(host):
        return False
    return not (host == socket.gethostname() and user == getpass.getuser())


def ssh(
    user: str,
    host: str,
    command: str,
    data: str | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "ssh",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=5",
            f"{user}@{host}",
            command,
        ],
        input=data,
        capture_output=True,
        text=True,
        check=False,
    )


def checked(result: subprocess.CompletedProcess[str], fallback: str) -> None:
    if result.returncode == 0:
        return
    detail = (result.stderr or result.stdout).strip().splitlines()
    fail(detail[-1] if detail else fallback)


def ensure_reachability(host: str, user: str) -> None:
    if host_is_here(host):
        return
    checked(ssh(user, host, "true"), f"cannot reach {user}@{host}")


def ensure_venv(host: str, user: str, project: Path) -> None:
    requirements = project / "requirements.txt"
    if is_remote(host, user):
        if not remote_file(host, user, requirements):
            fail(f"missing requirements.txt in {project.name}")
        text = (source_root() / "requirements.txt").read_text()
    else:
        if not requirements.is_file():
            fail(f"missing requirements.txt in {project.name}")
        text = requirements.read_text()
    names = _requirement_names(text)
    python = project / ".venv" / "bin" / "python"
    if is_remote(host, user):
        _ensure_venv_remote(host, user, project, python, names)
        return
    if not python.is_file():
        checked(
            subprocess.run(
                ["python3", "-m", "venv", str(project / ".venv")],
                capture_output=True,
                text=True,
                check=False,
            ),
            "python3 -m venv failed",
        )
    missing = _missing(python, names)
    if not missing:
        return
    warn(f"installing {', '.join(missing)}")
    checked(
        subprocess.run(
            [str(project / ".venv" / "bin" / "pip"), "install", "-r", str(requirements)],
            capture_output=True,
            text=True,
            check=False,
        ),
        "pip install failed",
    )


def ensure_env(host: str, user: str, project: Path, source: Path) -> dict[str, str]:
    """Read the destination .env, prompt, and return the answers. Does not write."""
    fixed, optional, required = _schema(source)
    example = _parse_env((source / ".env.example").read_text())
    existing = _destination_env(host, user, project / ".env")
    values: dict[str, str] = {}
    for key in fixed:
        value = existing.get(key) or example.get(key, "")
        if not value:
            fail(f"{key} has no value")
        values[key] = value
    for key in optional:
        current = existing.get(key) or example.get(key, "")
        if not current:
            fail(f"{key} is missing from .env.example")
        values[key] = _ask(key, current)
    for key in required:
        values[key] = _ask(key, existing.get(key))
    return values


def write_env(host: str, user: str, project: Path, values: dict[str, str]) -> None:
    text = "".join(f"{key}={value}\n" for key, value in values.items())
    path = project / ".env"
    if is_remote(host, user):
        command = (
            "python3 -c "
            + shlex.quote(
                "import pathlib, sys\n"
                "path = pathlib.Path(sys.argv[1])\n"
                "path.write_text(sys.stdin.read())\n"
                "path.chmod(0o600)\n"
            )
            + " "
            + shlex.quote(str(path))
        )
        checked(ssh(user, host, command, text), "could not write .env")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o600)


def source_root() -> Path:
    return Path(__file__).resolve().parents[2]


def project_path(basepath: str) -> Path:
    return Path(basepath).expanduser() / "research"


def remote_file(host: str, user: str, path: Path) -> bool:
    result = ssh(user, host, f"test -f {shlex.quote(str(path))}")
    return result.returncode == 0


def _write(color: str, message: str) -> None:
    sys.stderr.write(f"{color}[research deploy script] {message}{_RESET}\n")


def _requirement_names(text: str) -> list[str]:
    names: list[str] = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        token = line.split()[0]
        for separator in ("=", ">", "<", "~", "!"):
            token = token.split(separator, 1)[0]
        token = token.split("[", 1)[0]
        names.append(token)
    return names


def _missing(python: Path, names: list[str]) -> list[str]:
    if not names:
        return []
    result = subprocess.run(
        [str(python), "-c", _PROBE, *names],
        capture_output=True,
        text=True,
        check=False,
    )
    checked(result, "could not read the venv")
    return [line for line in result.stdout.splitlines() if line.strip()]


def _ensure_venv_remote(
    host: str,
    user: str,
    project: Path,
    python: Path,
    names: list[str],
) -> None:
    venv = project / ".venv"
    probe = ssh(user, host, f"test -x {shlex.quote(str(python))}")
    if probe.returncode != 0:
        checked(
            ssh(
                user,
                host,
                "mkdir -p "
                + shlex.quote(str(venv.parent))
                + " && python3 -m venv "
                + shlex.quote(str(venv)),
            ),
            "python3 -m venv failed",
        )
    listed = " ".join(shlex.quote(name) for name in names)
    found = ssh(
        user,
        host,
        shlex.quote(str(python)) + " -c " + shlex.quote(_PROBE) + " " + listed,
    )
    checked(found, "could not read the venv")
    missing = [line for line in found.stdout.splitlines() if line.strip()]
    if not missing:
        return
    warn(f"installing {', '.join(missing)}")
    pip = venv / "bin" / "pip"
    requirement = project / "requirements.txt"
    checked(
        ssh(
            user,
            host,
            shlex.quote(str(pip)) + " install -r " + shlex.quote(str(requirement)),
        ),
        "pip install failed",
    )


def _schema(source: Path) -> tuple[list[str], list[str], list[str]]:
    tag = _latest_tag(source)
    path = source / "releases" / tag / "config.yaml"
    if not path.is_file():
        fail(f"missing releases/{tag}/config.yaml")
    loaded: object = yaml.safe_load(path.read_text())
    if not isinstance(loaded, dict) or "env" not in loaded:
        fail(f"releases/{tag}/config.yaml must set env")
    env = loaded["env"]
    if not isinstance(env, dict):
        fail(f"releases/{tag}/config.yaml env must be a mapping")
    return (
        _names(env.get("fixed"), allow_null=True),
        _names(env.get("optional"), allow_null=False),
        _names(env.get("required"), allow_null=False),
    )


def _names(value: object, allow_null: bool) -> list[str]:
    if value is None and allow_null:
        return []
    if not isinstance(value, list):
        fail("env names must be a list of strings")
    names: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            fail("env names must be a list of strings")
        names.append(item.strip())
    return names


def _latest_tag(source: Path) -> str:
    result = subprocess.run(
        ["git", "tag", "--list", "v*"],
        cwd=source,
        capture_output=True,
        text=True,
        check=False,
    )
    checked(result, f"git tag failed in {source.name}")
    found: list[tuple[tuple[int, int, int], str]] = []
    for line in result.stdout.splitlines():
        tag = line.strip()
        match = _TAG.fullmatch(tag)
        if match is None:
            continue
        key = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
        found.append((key, tag))
    found.sort()
    if not found:
        fail(f"no release tag in {source.name}")
    return found[-1][1]


def _parse_env(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key and value.strip():
            values[key] = value.strip()
    return values


def _destination_env(host: str, user: str, path: Path) -> dict[str, str]:
    if is_remote(host, user):
        result = ssh(user, host, f"cat {shlex.quote(str(path))}")
        if result.returncode == 0:
            return _parse_env(result.stdout)
        detail = (result.stderr or "").strip()
        if "No such file" in detail:
            return {}
        checked(result, f"could not read {path}")
        return {}
    if not path.is_file():
        return {}
    return _parse_env(path.read_text())


def _ask(key: str, current: str | None) -> str:
    if current:
        entered = input(f"{key} [{current}]: ").strip()
        return entered or current
    while True:
        entered = input(f"{key}: ").strip()
        if entered:
            return entered
