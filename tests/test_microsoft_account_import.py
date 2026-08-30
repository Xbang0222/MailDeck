import unittest
import uuid
from unittest.mock import patch

from tests._import_app import clear_login_attempts, import_web_app_module


class MicrosoftAccountImportTests(unittest.TestCase):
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

    def _account_row(self, email_addr: str):
        connection = self.module.create_sqlite_connection()
        try:
            return connection.execute(
                """
                SELECT id, email, password, client_id, refresh_token, group_id,
                       account_type, provider, pool_status
                FROM accounts
                WHERE LOWER(email) = LOWER(?)
                LIMIT 1
                """,
                (email_addr,),
            ).fetchone()
        finally:
            connection.close()

    def _post_structured(self, client, accounts, **extra):
        payload = {"accounts": accounts, **extra}
        return client.post("/api/accounts", json=payload)

    def test_structured_import_returns_per_row_results_and_encrypts_secrets(self):
        client = self.app.test_client()
        self._login(client)

        unique = uuid.uuid4().hex
        email_addr = f"structured_{unique}@example.com"
        password = f"password_{unique}"
        client_id = f"client_{unique}"
        refresh_token = f"refresh_{unique}----middle----tail"

        response = self._post_structured(
            client,
            [
                {
                    "email": email_addr,
                    "password": password,
                    "client_id": client_id,
                    "refresh_token": refresh_token,
                },
                {
                    "email": f"invalid_{unique}@example.com",
                    "password": "password",
                    "client_id": "",
                    "refresh_token": "refresh-token",
                },
            ],
            add_to_pool=True,
        )

        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertTrue(body["success"])
        self.assertEqual(
            body["summary"],
            {
                "mode": "structured",
                "group_id": body["summary"]["group_id"],
                "total": 2,
                "total_lines": 2,
                "imported": 1,
                "overwritten": 0,
                "skipped": 0,
                "failed": 1,
                "duplicate_strategy": "skip",
                "errors_total": 1,
                "errors_returned": 1,
                "errors_truncated": False,
            },
        )
        self.assertEqual([item["status"] for item in body["results"]], ["imported", "failed"])
        self.assertEqual(body["results"][1]["index"], 2)
        self.assertEqual(body["results"][1]["line"], 2)
        self.assertNotIn(password, response.get_data(as_text=True))
        self.assertNotIn(refresh_token, response.get_data(as_text=True))

        row = self._account_row(email_addr)
        self.assertIsNotNone(row)
        self.assertTrue(row["password"].startswith("enc:"))
        self.assertTrue(row["refresh_token"].startswith("enc:"))
        self.assertEqual(self.module.decrypt_data(row["password"]), password)
        self.assertEqual(self.module.decrypt_data(row["refresh_token"]), refresh_token)
        self.assertEqual(row["client_id"], client_id)
        self.assertEqual(row["account_type"], "outlook")
        self.assertEqual(row["provider"], "outlook")
        self.assertIsNone(row["pool_status"])

    def test_missing_group_uses_resolved_default_group_instead_of_id_one(self):
        client = self.app.test_client()
        self._login(client)

        unique = uuid.uuid4().hex
        email_addr = f"default_group_{unique}@example.com"
        connection = self.module.create_sqlite_connection()
        try:
            cursor = connection.execute(
                "INSERT INTO groups (name, description, color) VALUES (?, '', '#123456')",
                (f"resolved_default_{unique}",),
            )
            resolved_default_group_id = int(cursor.lastrowid)
            connection.commit()
        finally:
            connection.close()

        self.assertNotEqual(resolved_default_group_id, 1)
        with patch(
            "outlook_web.controllers.accounts.groups_repo.get_default_group_id",
            return_value=resolved_default_group_id,
        ) as get_default_group_id:
            response = self._post_structured(
                client,
                [
                    {
                        "email": email_addr,
                        "password": "password",
                        "client_id": "client-id",
                        "refresh_token": "refresh-token",
                    }
                ],
            )

        self.assertEqual(response.status_code, 200)
        get_default_group_id.assert_called_once_with()
        self.assertEqual(response.get_json()["summary"]["group_id"], resolved_default_group_id)
        self.assertEqual(self._account_row(email_addr)["group_id"], resolved_default_group_id)

    def test_duplicate_strategy_skip_preserves_existing_credentials(self):
        client = self.app.test_client()
        self._login(client)

        unique = uuid.uuid4().hex
        email_addr = f"skip_{unique}@example.com"
        original = {
            "email": email_addr,
            "password": "original-password",
            "client_id": "original-client",
            "refresh_token": "original-refresh",
        }
        first = self._post_structured(client, [original])
        self.assertEqual(first.status_code, 200)

        response = self._post_structured(
            client,
            [
                {
                    "email": email_addr.upper(),
                    "password": "new-password",
                    "client_id": "new-client",
                    "refresh_token": "new-refresh",
                }
            ],
            duplicate_strategy="skip",
        )

        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual(body["summary"]["skipped"], 1)
        self.assertEqual(body["summary"]["overwritten"], 0)
        self.assertEqual(body["results"][0]["status"], "skipped")

        row = self._account_row(email_addr)
        self.assertEqual(self.module.decrypt_data(row["password"]), original["password"])
        self.assertEqual(row["client_id"], original["client_id"])
        self.assertEqual(self.module.decrypt_data(row["refresh_token"]), original["refresh_token"])

    def test_duplicate_strategy_overwrite_updates_credentials_and_group(self):
        client = self.app.test_client()
        self._login(client)

        unique = uuid.uuid4().hex
        email_addr = f"overwrite_{unique}@example.com"
        first = self._post_structured(
            client,
            [
                {
                    "email": email_addr,
                    "password": "original-password",
                    "client_id": "original-client",
                    "refresh_token": "original-refresh",
                }
            ],
        )
        self.assertEqual(first.status_code, 200)

        connection = self.module.create_sqlite_connection()
        try:
            cursor = connection.execute(
                "INSERT INTO groups (name, description, color) VALUES (?, '', '#654321')",
                (f"overwrite_target_{unique}",),
            )
            target_group_id = int(cursor.lastrowid)
            connection.commit()
        finally:
            connection.close()

        replacement = {
            "email": email_addr,
            "password": "new-password",
            "client_id": "new-client",
            "refresh_token": "new-refresh----with----delimiter",
        }
        response = self._post_structured(
            client,
            [replacement],
            group_id=target_group_id,
            duplicate_strategy="overwrite",
        )

        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual(body["summary"]["overwritten"], 1)
        self.assertEqual(body["summary"]["skipped"], 0)
        self.assertEqual(body["results"][0]["status"], "overwritten")

        row = self._account_row(email_addr)
        self.assertEqual(self.module.decrypt_data(row["password"]), replacement["password"])
        self.assertEqual(row["client_id"], replacement["client_id"])
        self.assertEqual(self.module.decrypt_data(row["refresh_token"]), replacement["refresh_token"])
        self.assertEqual(row["group_id"], target_group_id)

    def test_non_microsoft_provider_is_rejected_without_writing(self):
        client = self.app.test_client()
        self._login(client)

        unique = uuid.uuid4().hex
        email_addr = f"unsupported_{unique}@example.com"
        response = client.post(
            "/api/accounts",
            json={
                "provider": "temp_mail",
                "accounts": [
                    {
                        "email": email_addr,
                        "password": "password",
                        "client_id": "client-id",
                        "refresh_token": "refresh-token",
                    }
                ],
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.get_json()["error"]["code"],
            "ACCOUNT_IMPORT_PROVIDER_UNSUPPORTED",
        )
        self.assertIsNone(self._account_row(email_addr))

    def test_storage_error_rolls_back_the_entire_batch(self):
        client = self.app.test_client()
        self._login(client)

        unique = uuid.uuid4().hex
        first_email = f"rollback_first_{unique}@example.com"
        second_email = f"rollback_second_{unique}@example.com"
        real_encrypt = self.module.encrypt_data

        def fail_on_second_password(value):
            if value == "trigger-storage-error":
                raise RuntimeError("simulated encryption failure")
            return real_encrypt(value)

        with patch(
            "outlook_web.repositories.accounts.encrypt_data",
            side_effect=fail_on_second_password,
        ):
            response = self._post_structured(
                client,
                [
                    {
                        "email": first_email,
                        "password": "first-password",
                        "client_id": "first-client",
                        "refresh_token": "first-refresh",
                    },
                    {
                        "email": second_email,
                        "password": "trigger-storage-error",
                        "client_id": "second-client",
                        "refresh_token": "second-refresh",
                    },
                ],
            )

        self.assertEqual(response.status_code, 500)
        self.assertEqual(
            response.get_json()["error"]["code"],
            "ACCOUNT_IMPORT_DB_WRITE_FAILED",
        )
        self.assertIsNone(self._account_row(first_email))
        self.assertIsNone(self._account_row(second_email))

    def test_overwrite_does_not_convert_an_existing_imap_account(self):
        client = self.app.test_client()
        self._login(client)

        unique = uuid.uuid4().hex
        email_addr = f"keep_imap_{unique}@example.com"
        connection = self.module.create_sqlite_connection()
        try:
            group_row = connection.execute("SELECT id FROM groups WHERE name = '默认分组' LIMIT 1").fetchone()
            self.assertIsNotNone(group_row)
            connection.execute(
                """
                INSERT INTO accounts (
                    email, password, client_id, refresh_token, group_id,
                    account_type, provider, imap_host, imap_port, imap_password
                ) VALUES (?, '', '', '', ?, 'imap', 'custom', 'imap.example.com', 993, 'imap-secret')
                """,
                (email_addr, int(group_row["id"])),
            )
            connection.commit()
        finally:
            connection.close()

        response = self._post_structured(
            client,
            [
                {
                    "email": email_addr,
                    "password": "microsoft-password",
                    "client_id": "microsoft-client",
                    "refresh_token": "microsoft-refresh",
                }
            ],
            duplicate_strategy="overwrite",
        )

        self.assertEqual(response.status_code, 400)
        body = response.get_json()
        self.assertEqual(body["error"]["code"], "ACCOUNT_IMPORT_FAILED")
        self.assertEqual(body["summary"]["failed"], 1)
        self.assertIn("非 Microsoft", body["results"][0]["error"])

        row = self._account_row(email_addr)
        self.assertEqual(row["account_type"], "imap")
        self.assertEqual(row["provider"], "custom")
        self.assertEqual(row["client_id"], "")


if __name__ == "__main__":
    unittest.main()
