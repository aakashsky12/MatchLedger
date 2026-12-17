"""Check the deployed setup behavior with the same databases as the API suite."""

from unittest import TestCase
from unittest.mock import patch

from sqlalchemy import text

import main
from scripts.prepare_deploy import prepare
import test_api


class DeliveryTests(TestCase):
    setUp = test_api.ApiTests.setUp

    def test_production_bootstrap_is_private_and_fixture_is_repeatable(self):
        credentials = {
            "email": "owner@example.org",
            "password": "quality-demo-password-1234",
        }
        with (
            patch.dict(
                "os.environ", {"ENVIRONMENT": "production", "SESSION_SECRET": "x" * 40}
            ),
            patch.multiple(main, COOKIE_SECURE=True, SECRET="x" * 40),
        ):
            self.assertEqual(
                self.client.get("/api/v1/auth/status").json(), {"setup_required": False}
            )
            self.assertEqual(
                self.client.post("/api/v1/auth/register", json=credentials).status_code,
                403,
            )
            self.assertEqual(prepare(**credentials, seed_demo=True), 5)
            self.assertEqual(prepare("", "", seed_demo=True), 0)
            result = self.client.post("/api/v1/auth/login", json=credentials)
            self.assertEqual(result.status_code, 200, result.text)
            self.assertIn("Secure", result.headers["set-cookie"])
            with main.connection() as db:
                self.assertEqual(
                    db.execute(text("SELECT count(*) FROM users")).scalar_one(), 1
                )
                self.assertEqual(
                    db.execute(text("SELECT count(*) FROM vendors")).scalar_one(), 6
                )
                self.assertEqual(
                    db.execute(text("SELECT count(*) FROM batches")).scalar_one(), 5
                )
                self.assertEqual(
                    db.execute(text("SELECT count(*) FROM invoice_index")).scalar_one(),
                    31,
                )
                self.assertEqual(
                    db.execute(
                        text("SELECT count(*) FROM invoice_index WHERE flagged=1")
                    ).scalar_one(),
                    15,
                )
                self.assertEqual(
                    db.execute(
                        text("SELECT count(DISTINCT invoice_key) FROM invoice_index")
                    ).scalar_one(),
                    30,
                )
