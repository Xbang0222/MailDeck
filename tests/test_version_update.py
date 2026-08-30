"""MailDeck runtime update boundary tests.

Application image updates are intentionally handled outside the Web UI.  The
system blueprint keeps runtime health and database diagnostics only.
"""

import unittest

from tests._import_app import clear_login_attempts, import_web_app_module


class RuntimeUpdateBoundaryTests(unittest.TestCase):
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

    def test_image_update_endpoints_are_not_registered(self):
        client = self.app.test_client()
        self._login(client)

        for method, path in (
            (client.get, "/api/system/version-check"),
            (client.post, "/api/system/trigger-update"),
            (client.get, "/api/system/deployment-info"),
            (client.post, "/api/system/test-watchtower"),
        ):
            with self.subTest(path=path):
                response = method(path)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.get_json()["code"], "HTTP_ERROR")

    def test_health_and_database_diagnostics_remain_available(self):
        client = self.app.test_client()
        self._login(client)

        self.assertEqual(client.get("/healthz").status_code, 200)
        self.assertEqual(client.get("/api/system/health").status_code, 200)
        self.assertEqual(client.get("/api/system/diagnostics").status_code, 200)
        self.assertEqual(client.get("/api/system/upgrade-status").status_code, 200)


if __name__ == "__main__":
    unittest.main()
