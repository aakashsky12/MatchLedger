import unittest
import json
from concurrent.futures import ThreadPoolExecutor
from alembic import command
from alembic.config import Config
from sqlalchemy import text
import main
import test_api

v = "/api/v1"
auth = dict(email="admin@example.com", password="a-strong-password")
other = dict(email="review@example.com", password="a-reviewer-password")


class LegacyUpgrade(unittest.TestCase):
    setUp = test_api.ApiTests.setUp

    def seed_legacy(self, engine):
        cfg = Config(str(main.ROOT / "alembic.ini"))
        with engine.begin() as db:
            cfg.attributes["connection"] = db
            command.upgrade(cfg, "001")
        with engine.begin() as db:
            db.execute(text("DROP TABLE alembic_version"))
            db.execute(
                text(
                    "INSERT INTO users(email,password_hash,role) VALUES(:email,:hash,'admin')"
                ),
                dict(email=auth["email"], hash=main.password_hash(auth["password"])),
            )
            for _ in range(2):
                db.execute(
                    text("INSERT INTO batches(created_by,data) VALUES(1,:data)"),
                    dict(
                        data=json.dumps(
                            main.reconcile((main.ROOT / "sample.csv").read_text())
                        )
                    ),
                )
            db.execute(
                text(
                    "INSERT INTO invoice_reviews(batch_id,first_line,revision,reviewer,status,comment) VALUES(1,0,1,1,'Rejected','legacy note')"
                )
            )

    def test_backfill_and_repeat_start(self):
        main.init_db()
        if main.engine.dialect.name == "sqlite":
            import sqlite3
            from pathlib import Path
            from contextlib import closing

            (backup,) = Path(self.temp.name).glob("pre-phase2-*.sqlite3")
            with closing(sqlite3.connect(backup)) as old:
                self.assertEqual(
                    old.execute("SELECT count(*) FROM batches").fetchone(), (2,)
                )
                self.assertEqual(
                    old.execute("SELECT comment FROM invoice_reviews").fetchone(),
                    ("legacy note",),
                )
        c = self.client
        self.assertEqual(c.post(v + "/auth/login", json=auth).status_code, 200)
        r = c.get(v + "/invoices?batch=1&status=Rejected").json()
        self.assertEqual(r["total"], 1)
        self.assertEqual(r["items"][0]["history"][0]["comment"], "legacy note")
        self.assertEqual(r["items"][0]["duplicates"], [2])
        self.assertEqual(c.get(v + "/vendors").json()["total"], 7)
        self.assertEqual(c.get(v + "/audit?action=migration").json()["total"], 1)


class Operations(unittest.TestCase):
    setUp = test_api.ApiTests.setUp
    register_admin = test_api.ApiTests.register_admin

    def upload(self):
        response = self.client.post(
            v + "/batches",
            content=(main.ROOT / "sample.csv").read_bytes(),
            headers={"Content-Type": "text/csv"},
        )
        self.assertEqual(response.status_code, 201, response.text)

    def test_auth_controls(self):
        c = self.client
        self.assertEqual(
            c.post(
                v + "/auth/register", json=dict(auth, password="aaaaabbbbbbb")
            ).status_code,
            422,
        )
        self.assertEqual(
            c.post(
                v + "/auth/register",
                json=auth,
                headers={"Sec-Fetch-Site": "cross-site"},
            ).status_code,
            403,
        )
        self.register_admin()
        with self.assertLogs("matchledger.requests") as logs:
            self.assertEqual(c.get(v + "/auth/me").status_code, 200)
        self.assertNotIn(auth["email"], str(logs.output))
        del c.headers["X-MatchLedger"]
        for prefix in (v, "/api"):
            self.assertEqual(c.post(prefix + "/auth/logout").status_code, 403)
        self.assertEqual(c.get(v + "/auth/me").status_code, 200)

    def test_burst_and_limits(self):
        c = self.client
        for i in range(15):
            self.assertEqual(c.post(v + "/auth/login", json={}).status_code, 401)
        self.assertEqual(c.post("/api/auth/login", json={}).status_code, 429)
        self.assertEqual(
            c.post(v + "/documents/extract", content=b"x" * 8388609).status_code, 413
        )

    def test_page_and_search(self):
        self.register_admin()
        self.upload()
        c = self.client
        r = c.get(v + "/invoices?limit=2&offset=2").json()
        self.assertEqual((r["total"], len(r["items"])), (7, 2))
        self.assertEqual(c.get(v + "/invoices?limit=101").status_code, 422)
        vendor = c.get(v + "/vendors?q=bea").json()["items"][0]
        self.assertEqual(vendor["billed_paise"], 3045000)
        self.assertEqual(
            c.get(v + "/invoices?vendor_id=" + str(vendor["id"])).json()["total"], 1
        )
        self.assertEqual(c.get(v + "/vendors?q=%25").json()["total"], 0)
        self.assertIn("/api/v1/invoices", c.get("/openapi.json").json()["paths"])

    def test_policy_chain(self):
        self.register_admin()
        c = self.client
        self.assertEqual(c.post(v + "/users", json=other).status_code, 201)
        policy = v + "/settings/approvals"

        def rule(ids):
            return c.put(
                policy, json={"rules": [{"threshold_paise": 1600000, "approvers": ids}]}
            )

        for ids in [[1, 1], [1, 99], [2]]:
            self.assertEqual(rule(ids).status_code, 422)
        self.assertEqual(rule([2, 1]).status_code, 200)
        self.upload()
        self.assertEqual(c.put(policy, json={"rules": []}).status_code, 200)
        items = c.get(v + "/batches/1/reviews").json()
        self.assertEqual(items[0]["next_user"], 2)
        self.assertEqual(items[1]["chain"], [])
        path = "/api/batches/1/reviews/0"

        def approve(revision):
            return c.post(
                path, json=dict(status="Approved", comment="ok", revision=revision)
            )

        self.assertEqual(approve(0).status_code, 403)
        notice = c.get(v + "/notifications").json()["items"][0]["id"]
        c.post(v + "/auth/login", json=other)
        self.assertEqual(c.get(v + "/audit").status_code, 403)
        self.assertEqual(c.put(policy, json={"rules": []}).status_code, 403)
        self.assertEqual(c.post(v + f"/notifications/{notice}/read").status_code, 404)
        own = c.get(v + "/notifications?unread=true").json()["items"][0]["id"]
        self.assertEqual(c.post(v + f"/notifications/{own}/read").status_code, 204)
        self.assertEqual(approve(0).json()["status"], "Pending")
        self.assertEqual(approve(0).status_code, 409)
        self.assertEqual(approve(1).status_code, 403)
        c.post(v + "/auth/login", json=auth)
        self.assertEqual(approve(1).json()["status"], "Approved")
        self.assertEqual(c.get(v + "/audit?action=invoice.reviewed").json()["total"], 2)

    def test_simultaneous_reviews(self):
        self.register_admin()
        self.upload()

        def attempt(_):
            return self.client.post(
                v + "/batches/1/reviews/0", json=dict(status="Approved", revision=0)
            ).status_code

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(attempt, range(2))), [201, 409])
        self.assertEqual(
            self.client.get(v + "/audit?action=invoice.reviewed").json()["total"], 1
        )
