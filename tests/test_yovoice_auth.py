import os
import stat
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from common import ProjectError
from yovoice_auth import TOKEN_ENV, client_token, shared_token, token_file


class SharedTokenTests(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch("yovoice_auth.__file__", str(Path(home) / "scripts/yovoice_auth.py")))
        self.enterContext(patch.dict(os.environ, {TOKEN_ENV: "stale"}))
        self.assertEqual(token_file(), Path(home).resolve() / "yovoice.token")

    def test_simultaneous_launches_and_stale_environment(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            values = list(pool.map(lambda _: shared_token(create=True), range(12)))
        self.assertEqual(len(set(values)), 1)
        self.assertEqual(len(values[0]), 64)
        self.assertEqual(stat.S_IMODE(token_file().stat().st_mode), 0o600)
        for host in ("localhost", "127.0.0.1"):
            self.assertTrue(client_token(f"http://{host}:8080", TOKEN_ENV) == values[0])
        self.assertEqual(client_token("https://example.invalid", TOKEN_ENV), "stale")
        self.assertEqual(client_token("http://127.0.0.1:8080", "OTHER_TEST_TOKEN"), "")

    def test_explicit_environment_fallback_and_file_protection(self):
        self.assertEqual(client_token("http://127.0.0.1:8080", TOKEN_ENV), "stale")
        shared_token(create=True)
        path = token_file()
        path.chmod(0o644)
        with self.assertRaises(ProjectError):
            shared_token(create=True)
        path.chmod(0o600)
        path.write_text("invalid")
        with self.assertRaises(ProjectError):
            shared_token(create=True)
        self.assertEqual(path.read_text(), "invalid")
        path.unlink()
        path.symlink_to(path.parent / "missing")
        with self.assertRaises(ProjectError):
            shared_token(create=True)
