import unittest
from pathlib import Path
from unittest.mock import patch

from tests._import_app import clear_login_attempts, import_web_app_module

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class MailDeckRuntimeContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = import_web_app_module()
        cls.app = cls.module.app

    def setUp(self):
        with self.app.app_context():
            clear_login_attempts()

    def _login(self, client):
        response = client.post("/login", json={"password": "testpass123"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json().get("success"))

    def test_current_user_and_external_system_identity_use_maildeck(self):
        client = self.app.test_client()
        self._login(client)

        current_user = client.get("/api/auth/current-user")
        self.assertEqual(current_user.status_code, 200)
        self.assertEqual(current_user.get_json()["data"]["title"], "MailDeck")

        with (
            patch(
                "outlook_web.repositories.settings.get_external_api_key",
                return_value="contract-key",
            ),
            patch(
                "outlook_web.services.external_api.probe_instance_upstream",
                return_value={
                    "upstream_probe_ok": True,
                    "last_probe_at": "",
                    "last_probe_error": "",
                },
            ),
        ):
            external_health = client.get(
                "/api/external/health",
                headers={"X-API-Key": "contract-key"},
            )
        self.assertEqual(external_health.status_code, 200)
        self.assertEqual(external_health.get_json()["data"]["service"], "maildeck")

    def test_notification_test_payloads_use_maildeck_brand(self):
        from outlook_web.services import email_push, notification_dispatch, webhook_push

        with (
            patch.object(email_push, "get_saved_notification_recipient", return_value="notify@example.com"),
            patch.object(email_push, "send_email_message") as send_email,
        ):
            email_push.send_test_email()
        test_email = send_email.call_args.kwargs
        self.assertEqual(test_email["subject"], "[MailDeck] 测试邮件")
        self.assertIn("MailDeck", test_email["text_body"])
        self.assertIn("MailDeck", test_email["html_body"])

        with (
            patch.object(email_push, "get_saved_notification_recipient", return_value="notify@example.com"),
            patch.object(email_push, "send_email_message") as send_email,
        ):
            notification_dispatch.send_business_email_notification(
                {"source_type": "account", "label": "source@example.com"},
                {"subject": "hello", "sender": "sender@example.com"},
            )
        self.assertEqual(send_email.call_args.kwargs["subject"], "[MailDeck] source@example.com 收到新邮件")

        with (
            patch.object(webhook_push.settings_repo, "get_webhook_notification_enabled", return_value=True),
            patch.object(
                webhook_push.settings_repo,
                "get_webhook_notification_url",
                return_value="https://example.com/webhook",
            ),
            patch.object(webhook_push.settings_repo, "get_webhook_notification_token", return_value="token"),
            patch.object(
                webhook_push,
                "send_webhook_message",
                return_value={"status_code": 200, "duration_ms": 1, "attempts": 1},
            ) as send_webhook,
        ):
            webhook_push.send_test_webhook_message()
        webhook_text = send_webhook.call_args.kwargs["text_body"]
        self.assertIn("[MailDeck] Webhook 测试消息", webhook_text)
        self.assertIn("system@maildeck.local", webhook_text)

    def test_telegram_test_message_uses_maildeck_brand(self):
        client = self.app.test_client()
        self._login(client)

        def get_setting(key, default=""):
            return {
                "telegram_bot_token": "plain-test-token",
                "telegram_chat_id": "12345",
            }.get(key, default)

        with (
            patch(
                "outlook_web.controllers.settings_core.settings_repo.get_setting",
                side_effect=get_setting,
            ),
            patch(
                "outlook_web.services.telegram_push._send_telegram_message",
                return_value=True,
            ) as send_telegram,
        ):
            response = client.post("/api/settings/telegram-test", json={})

        self.assertEqual(response.status_code, 200)
        telegram_text = send_telegram.call_args.args[2]
        self.assertIn("MailDeck", telegram_text)
        self.assertNotIn("Outlook Email Plus", telegram_text)

    def test_self_update_routes_are_not_registered_but_diagnostics_remain(self):
        client = self.app.test_client()
        self._login(client)

        for method, path in (
            (client.get, "/api/system/version-check"),
            (client.post, "/api/system/trigger-update"),
            (client.get, "/api/system/deployment-info"),
            (client.post, "/api/system/test-watchtower"),
        ):
            with self.subTest(path=path):
                self.assertEqual(method(path).status_code, 404)

        self.assertEqual(client.get("/healthz").status_code, 200)
        self.assertEqual(client.get("/api/system/health").status_code, 200)
        self.assertEqual(client.get("/api/system/diagnostics").status_code, 200)
        self.assertEqual(client.get("/api/system/upgrade-status").status_code, 200)

    def test_settings_api_no_longer_exposes_or_accepts_update_runtime_fields(self):
        client = self.app.test_client()
        self._login(client)

        settings_response = client.get("/api/settings")
        self.assertEqual(settings_response.status_code, 200)
        settings = settings_response.get_json()["settings"]
        self.assertNotIn("watchtower_url", settings)
        self.assertNotIn("watchtower_token", settings)
        self.assertNotIn("update_method", settings)

        update_response = client.put(
            "/api/settings",
            json={
                "watchtower_url": "http://watchtower:8080",
                "watchtower_token": "token",
                "update_method": "docker_api",
            },
        )
        self.assertEqual(update_response.status_code, 400)
        self.assertFalse(update_response.get_json()["success"])

    def test_compose_is_single_local_build_without_update_runtime(self):
        compose = (PROJECT_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        dockerignore = (PROJECT_ROOT / ".dockerignore").read_text(encoding="utf-8")
        requirements = (PROJECT_ROOT / "requirements.txt").read_text(encoding="utf-8")

        self.assertIn("services:\n  maildeck:\n    build:", compose)
        self.assertNotIn("watchtower:", compose.lower())
        self.assertNotIn("docker.sock", compose)
        self.assertNotIn("ghcr.io/zeropointsix", compose)
        self.assertNotIn("guangshanshui/outlook-email-plus", compose)
        self.assertNotIn("\n    image:", compose)
        self.assertNotRegex(requirements, r"(?m)^docker(?:\[.*\])?[<>=~!]")
        self.assertRegex(dockerignore, r"(?m)^\.env$")
        self.assertRegex(dockerignore, r"(?m)^\.env\.\*$")
        self.assertRegex(dockerignore, r"(?m)^!\.env\.example$")

    def test_removed_product_surfaces_are_not_registered(self):
        client = self.app.test_client()
        self._login(client)

        for method, path in (
            (client.get, "/api/temp-emails"),
            (client.get, "/api/plugins"),
            (client.get, "/api/pool-admin/accounts"),
            (client.get, "/api/external/pool/stats"),
            (client.get, "/api/overview/pool"),
        ):
            with self.subTest(path=path):
                self.assertEqual(method(path).status_code, 404)


if __name__ == "__main__":
    unittest.main()
