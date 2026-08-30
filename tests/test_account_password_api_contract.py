"""账号密码显式读取接口契约测试。"""

from __future__ import annotations

import unittest
import uuid
from contextlib import redirect_stderr
from io import StringIO

from tests._import_app import clear_login_attempts, import_web_app_module


class AccountPasswordApiContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = import_web_app_module()
        cls.app = cls.module.app

    def setUp(self):
        self._created_account_ids: list[int] = []
        with self.app.app_context():
            clear_login_attempts()

    def tearDown(self):
        # 测试账号不应影响其他契约测试的分页、统计或搜索断言。
        if not self._created_account_ids:
            return
        with self.app.app_context():
            from outlook_web.db import get_db

            db = get_db()
            placeholders = ",".join("?" * len(self._created_account_ids))
            ids = self._created_account_ids
            db.execute(f"DELETE FROM account_refresh_logs WHERE account_id IN ({placeholders})", ids)
            db.execute(f"DELETE FROM account_tags WHERE account_id IN ({placeholders})", ids)
            db.execute(f"DELETE FROM account_claim_logs WHERE account_id IN ({placeholders})", ids)
            db.execute(f"DELETE FROM account_project_usage WHERE account_id IN ({placeholders})", ids)
            db.execute(f"DELETE FROM accounts WHERE id IN ({placeholders})", ids)
            db.commit()

    def _login(self, client):
        response = client.post("/login", json={"password": "testpass123"})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))

    def _insert_outlook(self):
        unique = uuid.uuid4().hex
        password = f"outlook-password-{unique}"
        refresh_token = f"refresh-token-{unique}"
        email_addr = f"credential_{unique}@outlook.com"
        conn = self.module.create_sqlite_connection()
        try:
            cursor = conn.execute(
                """
                INSERT INTO accounts
                    (email, password, client_id, refresh_token, account_type, provider, group_id, status)
                VALUES (?, ?, ?, ?, 'outlook', 'outlook', 1, 'active')
                """,
                (
                    email_addr,
                    self.module.encrypt_data(password),
                    f"client-{unique}",
                    self.module.encrypt_data(refresh_token),
                ),
            )
            conn.commit()
            account_id = int(cursor.lastrowid)
            self._created_account_ids.append(account_id)
            return account_id, email_addr, password, refresh_token
        finally:
            conn.close()

    def _insert_imap(self):
        unique = uuid.uuid4().hex
        password = f"imap-password-{unique}"
        email_addr = f"credential_{unique}@gmail.com"
        conn = self.module.create_sqlite_connection()
        try:
            cursor = conn.execute(
                """
                INSERT INTO accounts
                    (email, password, client_id, refresh_token, account_type, provider,
                     imap_host, imap_port, imap_password, group_id, status)
                VALUES (?, '', '', '', 'imap', 'gmail', 'imap.gmail.com', 993, ?, 1, 'active')
                """,
                (email_addr, self.module.encrypt_data(password)),
            )
            conn.commit()
            account_id = int(cursor.lastrowid)
            self._created_account_ids.append(account_id)
            return account_id, email_addr, password
        finally:
            conn.close()

    def test_requires_login(self):
        response = self.app.test_client().post("/api/accounts/1/password", json={})
        self.assertEqual(response.status_code, 401)
        body = response.get_json() or {}
        self.assertEqual((body.get("error") or {}).get("code"), "AUTH_REQUIRED")

    def test_post_requires_csrf_when_csrf_protection_is_enabled(self):
        original_enabled = self.app.config.get("WTF_CSRF_ENABLED")
        original_check_default = self.app.config.get("WTF_CSRF_CHECK_DEFAULT")
        self.app.config.update(WTF_CSRF_ENABLED=True, WTF_CSRF_CHECK_DEFAULT=True)
        try:
            client = self.app.test_client()
            self._login(client)
            response = client.post("/api/accounts/1/password", json={})
            self.assertEqual(response.status_code, 400)
            body = response.get_json() or {}
            self.assertEqual((body.get("error") or {}).get("code"), "CSRF_TOKEN_INVALID")
        finally:
            self.app.config.update(
                WTF_CSRF_ENABLED=original_enabled,
                WTF_CSRF_CHECK_DEFAULT=original_check_default,
            )

    def test_outlook_returns_only_password_and_never_refresh_token(self):
        account_id, email_addr, password, refresh_token = self._insert_outlook()
        client = self.app.test_client()
        self._login(client)

        # 普通列表和详情接口仍然不回显敏感值。
        detail = client.get(f"/api/accounts/{account_id}")
        self.assertEqual(detail.status_code, 200)
        detail_body = detail.get_json() or {}
        self.assertEqual((detail_body.get("account") or {}).get("password"), "")
        self.assertEqual((detail_body.get("account") or {}).get("refresh_token"), "")

        response = client.post(f"/api/accounts/{account_id}/password", json={})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        body = response.get_json() or {}
        self.assertTrue(body.get("success"))
        self.assertEqual(body.get("password"), password)
        self.assertNotIn("refresh_token", body)
        self.assertNotIn(refresh_token, response.get_data(as_text=True))
        self.assertEqual(response.headers.get("Cache-Control"), "no-store, no-cache, must-revalidate, max-age=0")

        # 搜索响应也不得意外带出密码。
        listed = client.get("/api/accounts", query_string={"search": email_addr})
        self.assertEqual(listed.status_code, 200)
        listed_body = listed.get_json() or {}
        self.assertTrue(listed_body.get("accounts"))
        self.assertNotIn("password", listed_body["accounts"][0])
        self.assertNotIn(refresh_token, listed.get_data(as_text=True))

    def test_imap_returns_imap_password_field_only(self):
        account_id, _email_addr, password = self._insert_imap()
        client = self.app.test_client()
        self._login(client)

        response = client.post(f"/api/accounts/{account_id}/password", json={})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        body = response.get_json() or {}
        self.assertTrue(body.get("success"))
        self.assertEqual(body.get("imap_password"), password)
        self.assertNotIn("password", body)
        self.assertNotIn("refresh_token", body)

    def test_historical_compatibility_account_is_rejected(self):
        unique = uuid.uuid4().hex
        conn = self.module.create_sqlite_connection()
        try:
            cursor = conn.execute(
                """
                INSERT INTO accounts
                    (email, password, client_id, refresh_token, account_type, provider, group_id, status)
                VALUES (?, ?, 'legacy-client', ?, 'outlook', 'temp_mail', 1, 'active')
                """,
                (
                    f"legacy_{unique}@example.com",
                    self.module.encrypt_data(f"legacy-password-{unique}"),
                    self.module.encrypt_data(f"legacy-refresh-{unique}"),
                ),
            )
            conn.commit()
            account_id = int(cursor.lastrowid)
            self._created_account_ids.append(account_id)
        finally:
            conn.close()

        client = self.app.test_client()
        self._login(client)
        response = client.post(f"/api/accounts/{account_id}/password", json={})
        self.assertEqual(response.status_code, 403)
        body = response.get_json() or {}
        self.assertEqual((body.get("error") or {}).get("code"), "HISTORICAL_ACCOUNT_CREDENTIAL_DENIED")

    def test_invalid_ciphertext_is_not_returned(self):
        unique = uuid.uuid4().hex
        conn = self.module.create_sqlite_connection()
        try:
            cursor = conn.execute(
                """
                INSERT INTO accounts
                    (email, password, client_id, refresh_token, account_type, provider, group_id, status)
                VALUES (?, 'enc:not-a-valid-token', 'client', 'refresh', 'outlook', 'outlook', 1, 'active')
                """,
                (f"broken_{unique}@outlook.com",),
            )
            conn.commit()
            account_id = int(cursor.lastrowid)
            self._created_account_ids.append(account_id)
        finally:
            conn.close()

        client = self.app.test_client()
        self._login(client)
        stderr = StringIO()
        with redirect_stderr(stderr):
            response = client.post(f"/api/accounts/{account_id}/password", json={})
        self.assertEqual(response.status_code, 500)
        body = response.get_json() or {}
        self.assertEqual((body.get("error") or {}).get("code"), "ACCOUNT_CREDENTIAL_DECRYPT_FAILED")
        self.assertNotIn("enc:not-a-valid-token", response.get_data(as_text=True))
        self.assertNotIn("enc:not-a-valid-token", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
