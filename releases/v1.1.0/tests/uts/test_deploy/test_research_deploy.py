"""Tests for deploy/research_deploy.py."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.config import ROOT
from deploy.research_deploy import _EXCLUDES, _mkdir, main


class TestResearchDeploy(unittest.TestCase):
    def test_main(self) -> None:
        self.assertEqual(main([]), 2)

    def test_main_one_arg(self) -> None:
        self.assertEqual(main(["only-one"]), 2)

    def test__mkdir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            _mkdir("mac", "user", project)
            self.assertTrue((project / "logs").is_dir())
            self.assertTrue((project / "data").is_dir())
            self.assertTrue((project / "runs").is_dir())

    def test_excludes(self) -> None:
        self.assertIn(".env", _EXCLUDES)
        self.assertIn(".venv", _EXCLUDES)
        self.assertIn("runs", _EXCLUDES)

    def test_script_and_unit(self) -> None:
        self.assertTrue((ROOT / "deploy" / "research_deploy.py").is_file())
        unit = (ROOT / "deploy" / "research.service").read_text(encoding="utf-8")
        self.assertIn("__PROJECT__", unit)
        self.assertIn("python main.py", unit)
