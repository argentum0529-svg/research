"""Process logging. Every log line in this repo goes through here."""

from __future__ import annotations

import logging
import sys
import traceback
from pathlib import Path

from core.config import ROOT

_GREEN = "\033[32m"
_YELLOW = "\033[33m"
_RED = "\033[31m"
_RESET = "\033[0m"
_LEVEL_COLOR = {
    logging.INFO: _GREEN,
    logging.WARNING: _YELLOW,
    logging.ERROR: _RED,
}
_FORMAT = "%(asctime)s %(levelname)s [%(origin)s] %(message)s"
_DATE = "%Y-%m-%d %H:%M:%S"

_logger = logging.getLogger("research")
_logger.setLevel(logging.INFO)
_logger.propagate = False
_logger.addHandler(logging.NullHandler())


class _OriginFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.origin = _origin()
        return True


class _ColorFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        color = _LEVEL_COLOR.get(record.levelno)
        if not color:
            return super().format(record)
        painted = logging.makeLogRecord(record.__dict__)
        painted.levelname = f"{color}{record.levelname}{_RESET}"
        return super().format(painted)


def _origin() -> str:
    frames: list[str] = []
    root = ROOT.resolve()
    for frame in traceback.extract_stack():
        path = Path(frame.filename).resolve()
        if ".venv" in path.parts or "site-packages" in path.parts:
            continue
        try:
            relative = path.relative_to(root)
        except ValueError:
            continue
        if relative == Path("core") / "logging.py":
            continue
        frames.append(f"{relative}:{frame.name}")
    frames.reverse()
    return " <= ".join(frames) if frames else "-"


def configure(log_dir: Path | None = None) -> None:
    if any(not isinstance(handler, logging.NullHandler) for handler in _logger.handlers):
        return
    origin = _OriginFilter()
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(_ColorFormatter(_FORMAT, datefmt=_DATE))
    stream.addFilter(origin)
    directory = log_dir or (ROOT / "logs")
    directory.mkdir(parents=True, exist_ok=True)
    file = logging.FileHandler(directory / "research.log")
    file.setFormatter(logging.Formatter(_FORMAT, datefmt=_DATE))
    file.addFilter(origin)
    _logger.addHandler(stream)
    _logger.addHandler(file)


def get_logger() -> logging.Logger:
    return _logger
