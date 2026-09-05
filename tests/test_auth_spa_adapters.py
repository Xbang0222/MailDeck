"""SPA / Ant Design Pro 鉴权适配端点测试。"""

from __future__ import annotations

import unittest

from tests._import_app import clear_login_attempts, import_web_app_module


class TestAuthSpaAdapters(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = import_web_app_module()
        cls.app = cls.module.app

    def setUp(self):
        with self.app.app_context():
            clear_login_attempts()
        # 每个用例独立 client，避免 session 串扰
        self.client = self.app.test_client()

    def _login(self, password: str = "testpass123"):
        resp = self.client.post("/login", json={"password": password})
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))
        data = resp.get_json()
        self.assertTrue(data.get("success"))

    def test_current_user_requires_login(self):
        resp = self.client.get("/api/auth/current-user")
        self.assertEqual(resp.status_code, 401)
        data = resp.get_json()
        self.assertFalse(data.get("success"))
        self.assertTrue(data.get("need_login"))

    def test_current_user_after_login(self):
        self._login()
        resp = self.client.get("/api/auth/current-user")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data.get("success"))
        user = data.get("data") or {}
        self.assertEqual(user.get("access"), "admin")
        self.assertEqual(user.get("userid"), "admin")
        self.assertTrue(user.get("name"))

    def test_api_logout_json(self):
        self._login()
        csrf_token = self.client.get("/api/csrf-token").get_json()["csrf_token"]
        resp = self.client.post(
            "/api/auth/logout",
            headers={"Accept": "application/json", "X-CSRFToken": csrf_token},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data.get("success"))

        # 退出后 current-user 应 401
        resp2 = self.client.get("/api/auth/current-user")
        self.assertEqual(resp2.status_code, 401)
        data2 = resp2.get_json()
        self.assertTrue(data2.get("need_login"))

    def test_logout_get_is_not_allowed_and_does_not_revoke_session(self):
        self._login()
        resp = self.client.get("/logout", follow_redirects=False)
        # SPA catch-all may serve the application shell, but must not run logout.
        self.assertEqual(resp.status_code, 200)
        # GET 不得产生退出的状态变化。
        resp2 = self.client.get("/api/auth/current-user")
        self.assertEqual(resp2.status_code, 200)

    def test_logout_accept_json_returns_json(self):
        """POST /logout 保留 JSON 客户端兼容性。"""
        self._login()
        csrf_token = self.client.get("/api/csrf-token").get_json()["csrf_token"]
        resp = self.client.post(
            "/logout",
            headers={"Accept": "application/json", "X-CSRFToken": csrf_token},
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data.get("success"))

    def test_logout_requires_csrf_and_clears_legacy_auth_marker(self):
        original_enabled = self.app.config.get("WTF_CSRF_ENABLED")
        original_check_default = self.app.config.get("WTF_CSRF_CHECK_DEFAULT")
        self.app.config.update(WTF_CSRF_ENABLED=True, WTF_CSRF_CHECK_DEFAULT=True)
        try:
            self._login()
            rejected = self.client.post("/api/auth/logout")
            self.assertEqual(rejected.status_code, 400)
            self.assertEqual(self.client.get("/api/auth/current-user").status_code, 200)

            csrf_token = self.client.get("/api/csrf-token").get_json()["csrf_token"]
            with self.client.session_transaction() as sess:
                sess["user_id"] = "legacy-admin"
            response = self.client.post(
                "/api/auth/logout",
                headers={"X-CSRFToken": csrf_token},
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(self.client.get("/api/auth/current-user").status_code, 401)
        finally:
            self.app.config.update(
                WTF_CSRF_ENABLED=original_enabled,
                WTF_CSRF_CHECK_DEFAULT=original_check_default,
            )


if __name__ == "__main__":
    unittest.main()
