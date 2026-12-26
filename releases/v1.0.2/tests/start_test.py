"""Run the unit and end-to-end tests for this release."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path


def main() -> int:
    module_root = Path(__file__).resolve().parents[3]
    tests = Path(__file__).resolve().parent
    sys.path.insert(0, str(module_root))
    pytest = module_root / ".venv" / "bin" / "pytest"
    command = [str(pytest)] if pytest.is_file() else [sys.executable, "-m", "pytest"]
    app = subprocess.run(command, cwd=module_root, check=False)
    if app.returncode != 0:
        return app.returncode
    loader = unittest.defaultTestLoader
    suite = unittest.TestSuite()
    for folder in ("uts", "e2e"):
        path = tests / folder
        if not path.is_dir():
            continue
        suite.addTests(
            loader.discover(
                str(path),
                pattern="test_*.py",
                top_level_dir=str(tests),
            )
        )
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
