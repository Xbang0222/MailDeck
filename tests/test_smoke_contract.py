import tempfile
import unittest
from pathlib import Path
from unittest import mock

from outlook_web import spa as spa_support
from tests._import_app import clear_login_attempts, import_web_app_module


class SmokeContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = import_web_app_module()
        cls.app = cls.module.app

    def setUp(self):
        # 每个测试前清理登录限制记录，避免测试间互相影响
        with self.app.app_context():
            clear_login_attempts()

    def _login(self, client):
        resp = client.post("/login", json={"password": "testpass123"})
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data.get("success"), True)

    def test_healthz_contract(self):
        client = self.app.test_client()
        resp = client.get("/healthz")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data.get("status"), "ok")
        # 新增字段：用于前端判断是否发生重启
        self.assertTrue(data.get("boot_id"))
        self.assertTrue(data.get("version"))

    def test_pages_are_accessible(self):
        client = self.app.test_client()
        with tempfile.TemporaryDirectory() as tmpdir:
            dist = Path(tmpdir)
            (dist / "index.html").write_text(
                '<!doctype html><html><body><div id="root"></div>' '<script src="/umi.test.js"></script></body></html>',
                encoding="utf-8",
            )
            with mock.patch.object(spa_support, "spa_dist_dir", return_value=dist):
                # 登录页未登录也可访问；主页仍要求登录。
                login_page = client.get("/login")
                self.assertEqual(login_page.status_code, 200)
                self.assertIn("text/html", login_page.content_type)
                self.assertIn('id="root"', login_page.get_data(as_text=True))

                self._login(client)
                home_page = client.get("/")
                self.assertEqual(home_page.status_code, 200)
                self.assertIn("text/html", home_page.content_type)
                self.assertIn('src="/umi.test.js"', home_page.get_data(as_text=True))

    def test_spa_build_is_required_for_pages(self):
        client = self.app.test_client()
        with tempfile.TemporaryDirectory() as tmpdir:
            with mock.patch.object(spa_support, "spa_dist_dir", return_value=Path(tmpdir)):
                self.assertEqual(client.get("/login").status_code, 503)

                self._login(client)
                self.assertEqual(client.get("/").status_code, 503)

    def test_contract_sampled_endpoints_after_login(self):
        client = self.app.test_client()
        self._login(client)

        resp = client.get("/api/system/health")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data.get("success"), True)
        health = data.get("health") or {}
        self.assertIn("service", health)
        self.assertIn("database", health)
        self.assertIn("scheduler", health)
        self.assertIn("refresh", health)

        resp = client.get("/api/scheduler/status")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data.get("success"), True)
        self.assertIn("scheduler", data)
        self.assertIn("refresh", data)

        resp = client.get("/api/system/upgrade-status")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data.get("success"), True)
        upgrade = data.get("upgrade") or {}
        self.assertIn("schema_version", upgrade)
        self.assertIn("target_version", upgrade)
        self.assertIn("up_to_date", upgrade)
        self.assertIn("backup_hint", upgrade)

        resp = client.get("/api/groups")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data.get("success"), True)
        self.assertIsInstance(data.get("groups"), list)

        resp = client.get("/api/tags")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data.get("success"), True)
        self.assertIsInstance(data.get("tags"), list)

        resp = client.get("/api/accounts")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data.get("success"), True)
        self.assertIsInstance(data.get("accounts"), list)

        resp = client.get("/api/audit-logs")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data.get("success"), True)
        self.assertIsInstance(data.get("logs"), list)
        self.assertIn("total", data)
        self.assertIn("limit", data)
        self.assertIn("offset", data)
