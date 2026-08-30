from __future__ import annotations

import unittest

from tests._import_app import clear_login_attempts, import_web_app_module

CORE_KEYS = {
    "enable_auto_polling",
    "polling_interval",
    "polling_count",
    "enable_scheduled_refresh",
    "use_cron_schedule",
    "refresh_cron",
    "refresh_interval_days",
    "refresh_delay_seconds",
    "email_notification_enabled",
    "email_notification_recipient",
    "telegram_bot_token",
    "telegram_chat_id",
    "telegram_poll_interval",
    "telegram_proxy_url",
    "webhook_notification_enabled",
    "webhook_notification_url",
    "webhook_notification_token",
    "login_password",
}


class CoreSettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = import_web_app_module()
        cls.app = cls.module.app

    def setUp(self):
        with self.app.app_context():
            clear_login_attempts()
        connection = self.module.create_sqlite_connection()
        try:
            placeholders = ",".join("?" for _ in CORE_KEYS)
            rows = connection.execute(
                f"SELECT key, value FROM settings WHERE key IN ({placeholders})",
                tuple(CORE_KEYS),
            ).fetchall()
            self._snapshot = {row["key"]: row["value"] for row in rows}
        finally:
            connection.close()

        self.client = self.app.test_client()
        response = self.client.post("/login", json={"password": "testpass123"})
        self.assertEqual(response.status_code, 200)

    def tearDown(self):
        connection = self.module.create_sqlite_connection()
        try:
            placeholders = ",".join("?" for _ in CORE_KEYS)
            connection.execute(
                f"DELETE FROM settings WHERE key IN ({placeholders})",
                tuple(CORE_KEYS),
            )
            connection.executemany(
                "INSERT INTO settings (key, value) VALUES (?, ?)",
                list(self._snapshot.items()),
            )
            connection.commit()
        finally:
            connection.close()

    def _set(self, **values: str) -> None:
        connection = self.module.create_sqlite_connection()
        try:
            connection.executemany(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                list(values.items()),
            )
            connection.commit()
        finally:
            connection.close()

    def _get_raw(self, key: str) -> str:
        connection = self.module.create_sqlite_connection()
        try:
            row = connection.execute(
                "SELECT value FROM settings WHERE key = ?",
                (key,),
            ).fetchone()
            return row["value"] if row else ""
        finally:
            connection.close()

    def test_get_returns_only_core_fields_and_masks_secrets(self):
        from outlook_web.security.crypto import encrypt_data

        telegram_token = "telegram-secret-value"
        webhook_token = "webhook-secret-value"
        with self.app.app_context():
            encrypted_telegram = encrypt_data(telegram_token)
            encrypted_webhook = encrypt_data(webhook_token)
        self._set(
            telegram_bot_token=encrypted_telegram,
            webhook_notification_token=encrypted_webhook,
            enable_auto_polling="true",
            use_cron_schedule="false",
        )

        response = self.client.get("/api/settings")
        self.assertEqual(response.status_code, 200)
        settings = response.get_json()["settings"]

        self.assertTrue(settings["enable_auto_polling"])
        self.assertFalse(settings["use_cron_schedule"])
        self.assertNotIn(telegram_token, response.get_data(as_text=True))
        self.assertNotIn(webhook_token, response.get_data(as_text=True))
        self.assertIn("*", settings["telegram_bot_token"])
        self.assertIn("*", settings["webhook_notification_token"])
        for removed in (
            "temp_mail_provider",
            "external_api_keys",
            "verification_ai_enabled",
            "watchtower_url",
            "pool_external_enabled",
        ):
            self.assertNotIn(removed, settings)

    def test_masked_tokens_do_not_overwrite_saved_secrets(self):
        from outlook_web.security.crypto import encrypt_data

        with self.app.app_context():
            encrypted_telegram = encrypt_data("telegram-secret-value")
            encrypted_webhook = encrypt_data("webhook-secret-value")
        self._set(
            telegram_bot_token=encrypted_telegram,
            webhook_notification_token=encrypted_webhook,
        )
        masks = self.client.get("/api/settings").get_json()["settings"]

        response = self.client.put(
            "/api/settings",
            json={
                "telegram_bot_token": masks["telegram_bot_token"],
                "webhook_notification_token": masks["webhook_notification_token"],
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._get_raw("telegram_bot_token"), encrypted_telegram)
        self.assertEqual(self._get_raw("webhook_notification_token"), encrypted_webhook)

    def test_invalid_update_is_atomic(self):
        self._set(polling_interval="10", webhook_notification_url="")
        response = self.client.put(
            "/api/settings",
            json={
                "polling_interval": 20,
                "webhook_notification_enabled": True,
                "webhook_notification_url": "ftp://invalid.example.com",
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self._get_raw("polling_interval"), "10")
        self.assertEqual(self._get_raw("webhook_notification_url"), "")

    def test_password_is_hashed_and_never_echoed(self):
        from outlook_web.security.crypto import verify_password

        password = "new-password-123"
        response = self.client.put(
            "/api/settings",
            json={"login_password": password},
        )
        self.assertEqual(response.status_code, 200)
        stored = self._get_raw("login_password")
        self.assertNotEqual(stored, password)
        self.assertTrue(verify_password(password, stored))
        self.assertNotIn(password, response.get_data(as_text=True))

    def test_removed_registration_settings_endpoints_are_not_found(self):
        requests = (
            ("post", "/api/settings/verification-ai-test"),
            ("post", "/api/settings/verification-ai-models"),
            ("post", "/api/settings/cf-worker-sync-domains"),
            ("get", "/api/settings/external-api-key/plaintext"),
            ("post", "/api/settings/external-api-keys"),
            ("post", "/api/settings/test-telegram-proxy"),
        )
        for method, path in requests:
            with self.subTest(path=path):
                response = self.client.open(path, method=method.upper(), json={})
                self.assertEqual(response.status_code, 404)

    def test_unknown_setting_field_is_rejected(self):
        before = self._get_raw("temp_mail_provider")
        response = self.client.put(
            "/api/settings",
            json={"temp_mail_provider": "legacy_bridge"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self._get_raw("temp_mail_provider"), before)


if __name__ == "__main__":
    unittest.main()
