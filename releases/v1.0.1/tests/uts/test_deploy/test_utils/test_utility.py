"""Tests for deploy/utils/utility.py."""

from __future__ import annotations

import socket
import unittest
from pathlib import Path

from deploy.utils.utility import (
    _parse_env,
    _requirement_names,
    is_mac,
    is_remote,
    project_path,
    source_root,
)


class TestUtility(unittest.TestCase):
    def test_is_mac(self) -> None:
        self.assertTrue(is_mac("Mac"))
        self.assertTrue(is_mac("mac.lan"))
        self.assertFalse(is_mac("argentum"))

    def test_is_remote(self) -> None:
        self.assertFalse(is_remote("mac", "someone"))
        self.assertFalse(is_remote(socket.gethostname(), __import__("getpass").getuser()))

    def test_project_path(self) -> None:
        self.assertEqual(project_path("/home/prod"), Path("/home/prod/research"))

    def test_source_root(self) -> None:
        self.assertTrue((source_root() / "main.py").is_file())

    def test__requirement_names(self) -> None:
        text = (source_root() / "requirements.txt").read_text(encoding="utf-8")
        names = _requirement_names(text)
        self.assertIn("fastapi", names)
        self.assertIn("uvicorn", names)
        self.assertIn("httpx", names)

    def test__parse_env(self) -> None:
        parsed = _parse_env("# c\n\nRESEARCH_HOST=127.0.0.1\nEMPTY=\n")
        self.assertEqual(parsed, {"RESEARCH_HOST": "127.0.0.1"})
