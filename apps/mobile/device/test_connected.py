"""Unit tests for connected paper-only QA origin validation and project generation."""

from __future__ import annotations

from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from check_connected import check_project
from prepare_connected import prepare
from qa_origin import AUTH_RETURN_PATHS, approved_qa_origin


VALID_ORIGIN = "https://paper-qa.example.invalid"


class OriginTests(unittest.TestCase):
    def test_accepts_single_https_origin(self):
        self.assertEqual(approved_qa_origin(VALID_ORIGIN), VALID_ORIGIN)
        self.assertEqual(approved_qa_origin(VALID_ORIGIN + "/"), VALID_ORIGIN)

    def test_missing_origin_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "PAPER_QA_ORIGIN"):
            approved_qa_origin(None)
        with self.assertRaisesRegex(ValueError, "PAPER_QA_ORIGIN"):
            approved_qa_origin("  ")

    def test_rejects_http_path_port_and_credentials(self):
        for value in (
            "http://paper-qa.example.invalid",
            "https://paper-qa.example.invalid/dashboard",
            "https://paper-qa.example.invalid:443",
            "https://user:pass@paper-qa.example.invalid",
        ):
            with self.assertRaises(ValueError):
                approved_qa_origin(value)

    def test_rejects_loopback_and_local_network(self):
        for value in (
            "https://127.0.0.1",
            "https://localhost",
            "https://192.168.1.20",
            "https://10.0.0.8",
            "https://qa.local",
        ):
            with self.assertRaisesRegex(ValueError, "loopback"):
                approved_qa_origin(value)

    def test_rejects_production_origins(self):
        for value in (
            "https://crypto-ninja.app",
            "https://www.crypto-ninja.app",
            "https://cryptoninja-navy.vercel.app",
            "https://cryptoninja-o0cg.onrender.com",
        ):
            with self.assertRaisesRegex(ValueError, "production"):
                approved_qa_origin(value)


class ConnectedProjectTests(unittest.TestCase):
    def _prepare(self, platform: str) -> Path:
        destination = Path(tempfile.mkdtemp()) / platform
        prepare(platform, destination, VALID_ORIGIN)
        return destination

    def test_android_connected_project(self):
        project = self._prepare("android")
        check_project(project, "android", VALID_ORIGIN)
        config = (project / "config.xml").read_text()
        self.assertIn("app.cryptoninja.android", config)
        self.assertIn("android.permission.INTERNET", config)
        for path in AUTH_RETURN_PATHS:
            self.assertIn(path, config)
        self.assertNotIn("127.0.0.1", config)
        self.assertNotIn("Open Crypto Ninja", (project / "www" / "index.html").read_text())

    def test_ios_connected_project(self):
        project = self._prepare("ios")
        check_project(project, "ios", VALID_ORIGIN)
        config = (project / "config.xml").read_text()
        self.assertIn("app.cryptoninja.ios", config)
        self.assertNotIn("NSAllowsLocalNetworking", config)
        self.assertNotIn("review_network", config)

    def test_prepare_script_requires_origin(self):
        destination = Path(tempfile.mkdtemp()) / "missing-origin"
        env = os.environ.copy()
        env.pop("PAPER_QA_ORIGIN", None)
        result = subprocess.run(
            [sys.executable, str(ROOT / "prepare_connected.py"), "android", str(destination)],
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("PAPER_QA_ORIGIN", result.stderr + result.stdout)
        self.assertFalse(destination.exists())

    def test_offline_prepare_script_stays_separate(self):
        source = (ROOT / "prepare.py").read_text()
        self.assertIn("app.cryptoninja.android", source)
        self.assertIn("app.cryptoninja.ios", source)
        self.assertNotIn("PAPER_QA_ORIGIN", source)
        self.assertNotIn("allow-navigation", source)


if __name__ == "__main__":
    unittest.main()
