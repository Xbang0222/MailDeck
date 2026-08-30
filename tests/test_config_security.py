from __future__ import annotations

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from outlook_web import config
from start import ensure_env_file


class ConfigSecurityTests(unittest.TestCase):
    def test_secret_key_rejects_missing_placeholder_and_short_values(self):
        for value in (None, "your-secret-key-here", "short"):
            env = {} if value is None else {"SECRET_KEY": value}
            with self.subTest(value=value), patch.dict(os.environ, env, clear=True):
                with self.assertRaises(RuntimeError):
                    config.require_secret_key()

    def test_login_password_rejects_missing_known_and_short_values(self):
        for value in (None, "admin123", "replace-with-a-strong-password", "short"):
            env = {} if value is None else {"LOGIN_PASSWORD": value}
            with self.subTest(value=value), patch.dict(os.environ, env, clear=True):
                with self.assertRaises(RuntimeError):
                    config.get_login_password_default()

    def test_valid_credentials_are_accepted(self):
        with patch.dict(
            os.environ,
            {
                "SECRET_KEY": "s" * 32,
                "LOGIN_PASSWORD": "safe-login-password",
            },
            clear=True,
        ):
            self.assertEqual(config.require_secret_key(), "s" * 32)
            self.assertEqual(
                config.get_login_password_default(),
                "safe-login-password",
            )

    def test_first_start_writes_credentials_without_printing_them(self):
        with tempfile.TemporaryDirectory(prefix="maildeck-start-") as temp_dir:
            temp_path = Path(temp_dir)
            (temp_path / ".env.example").write_text(
                "SECRET_KEY=your-secret-key-here\n" "LOGIN_PASSWORD=replace-with-a-strong-password\n",
                encoding="utf-8",
            )

            old_cwd = Path.cwd()
            output = io.StringIO()
            try:
                os.chdir(temp_path)
                with contextlib.redirect_stdout(output):
                    ensure_env_file()
            finally:
                os.chdir(old_cwd)

            env_text = (temp_path / ".env").read_text(encoding="utf-8")
            generated = dict(line.split("=", 1) for line in env_text.splitlines() if "=" in line)
            self.assertGreaterEqual(len(generated["SECRET_KEY"]), 32)
            self.assertGreaterEqual(len(generated["LOGIN_PASSWORD"]), 8)
            self.assertNotIn(generated["SECRET_KEY"], output.getvalue())
            self.assertNotIn(generated["LOGIN_PASSWORD"], output.getvalue())


if __name__ == "__main__":
    unittest.main()
