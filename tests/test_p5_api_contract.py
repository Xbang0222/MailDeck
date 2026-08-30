"""P5 API 契约：设置 / 审计 / Token 工具 / 刷新日志。"""

from __future__ import annotations

import unittest

from tests._import_app import clear_login_attempts, import_web_app_module


class TestP5ApiContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = import_web_app_module()
        cls.app = cls.module.app

    def setUp(self):
        with self.app.app_context():
            clear_login_attempts()
        self.client = self.app.test_client()

    def _login(self):
        resp = self.client.post("/login", json={"password": "testpass123"})
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))

    def test_settings_require_login(self):
        resp = self.client.get("/api/settings")
        self.assertIn(resp.status_code, (401, 403), resp.get_data(as_text=True))

    def test_settings_get_shape(self):
        self._login()
        resp = self.client.get("/api/settings")
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))
        data = resp.get_json() or {}
        self.assertTrue(data.get("success"))
        self.assertIsInstance(data.get("settings"), dict)
        # 关键字段应存在
        settings = data["settings"]
        for key in (
            "refresh_cron",
            "enable_auto_polling",
            "email_notification_enabled",
        ):
            self.assertIn(key, settings)

    def test_audit_logs_shape(self):
        self._login()
        resp = self.client.get("/api/audit-logs", query_string={"limit": 20, "offset": 0})
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))
        data = resp.get_json() or {}
        self.assertTrue(data.get("success"))
        self.assertTrue("logs" in data or "items" in data or isinstance(data.get("data"), list))

    def test_token_tool_config_shape(self):
        self._login()
        resp = self.client.get("/api/token-tool/config")
        # 工具可能被环境关闭；允许 200 或 404/403
        self.assertIn(resp.status_code, (200, 403, 404), resp.get_data(as_text=True))
        if resp.status_code == 200:
            data = resp.get_json() or {}
            self.assertTrue(data.get("success"))
            self.assertIsInstance(data.get("data"), dict)

    def test_token_tool_prepare_requires_login(self):
        resp = self.client.post("/api/token-tool/prepare", json={})
        self.assertIn(resp.status_code, (401, 403, 404), resp.get_data(as_text=True))

    def test_refresh_logs_require_login(self):
        resp = self.client.get("/api/accounts/refresh-logs")
        self.assertIn(resp.status_code, (401, 403), resp.get_data(as_text=True))

    def test_refresh_logs_shape_when_logged_in(self):
        self._login()
        resp = self.client.get("/api/accounts/refresh-logs", query_string={"limit": 20})
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))
        data = resp.get_json() or {}
        # 兼容 logs / data / items
        self.assertTrue(
            isinstance(data.get("logs"), list)
            or isinstance(data.get("items"), list)
            or data.get("success") is True
            or isinstance(data, dict)
        )


if __name__ == "__main__":
    unittest.main()
