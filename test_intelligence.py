import os
import unittest
from unittest.mock import patch

import httpx

import intelligence as ai
import test_api

SAMPLE = """Vendor: Harbor Office
Invoice No. INV-5003
Invoice Date: 2026-12-17
Desk Lamp 10 1,450.00 14,500.00
GST: 2,610.00
Grand total: INR 17,110.00"""


class Extraction(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, ML_LOCAL_AI=""))

    async def test_labels_and_indian_currency(self):
        r = await ai.analyze(SAMPLE)
        self.assertEqual(
            [v.value for v in r.fields.values()],
            ["Harbor Office", "INV-5003", "2026-12-17", "2610.00", "17110.00"],
        )
        self.assertEqual(r.items[0].quantity.value, "10")
        self.assertEqual(r.items[0].amount.value, "14500.00")
        self.assertEqual(r.warnings, [])
        self.assertEqual(
            (await ai.analyze("Total: ₹1,25,000")).fields["total"].value, "125000"
        )

    async def test_unreliable_amounts(self):
        r = await ai.analyze(
            "GST 18%\nDesk lamp 2 50 120\nTotal: 115\nDate: 31/02/2026"
        )
        self.assertEqual(r.fields["tax"].value, "")
        self.assertLess(r.fields["date"].confidence, 80)
        self.assertLess(r.fields["total"].confidence, 80)
        self.assertLess(r.items[0].amount.confidence, 80)

    async def test_ambiguous(self):
        r = await ai.analyze("Total: 5\nGrand total: 10\nDate: 01-02-2026")
        self.assertLess(r.fields["total"].confidence, 80)
        self.assertLess(r.fields["date"].confidence, 80)
        self.assertTrue(r.review_required)

    async def test_no_invention(self):
        os.environ["ML_LOCAL_AI"] = "local"
        fake = ai.Raw(
            vendor="Invented",
            invoice="INV-42",
            date="",
            tax="18",
            total="500",
            items=[
                ai.RawItem(
                    description="Missing", quantity="1", unit_price="500", amount="500"
                )
            ],
        )
        with patch.object(ai, "request_model", return_value=fake):
            r = await ai.analyze("Reference INV-42\nGST 18%\nNet payable 1500")
        self.assertEqual(r.fields["vendor"].value, "")
        self.assertEqual(r.fields["invoice"].value, "INV-42")
        self.assertLess(r.fields["invoice"].confidence, 80)
        self.assertEqual(r.fields["tax"].value, "")
        self.assertEqual(r.items, [])

    async def test_split_tax(self):
        draft = await ai.analyze("CGST: 90\nSGST: 90\nTotal: 1180")
        self.assertFalse(draft.fields["tax"].value)
        self.assertIn("Split GST", draft.warnings[0])

    async def test_nonstandard_model_row(self):
        os.environ["ML_LOCAL_AI"] = "local"
        raw = ai.Raw(
            vendor="",
            invoice="",
            date="",
            tax="",
            total="",
            items=[
                ai.RawItem(description="Pen", quantity="2", unit_price="5", amount="10")
            ],
        )
        with patch.object(ai, "request_model", return_value=raw):
            draft = await ai.analyze("Pen qty 2 at INR 5 each, extended 10")
            self.assertEqual(draft.items[0].amount.value, "10")
            self.assertEqual(draft.items[0].amount.source, "model")

    async def test_fallback(self):
        os.environ["ML_LOCAL_AI"] = "local"
        for error in [httpx.ConnectError("offline"), TimeoutError(), ValueError()]:
            with patch.object(ai, "request_model", side_effect=error):
                r = await ai.analyze(SAMPLE)
                self.assertEqual(r.mode, "rules")
                self.assertTrue(r.warnings)
                self.assertEqual(r.fields["invoice"].value, "INV-5003")

    async def test_long_input(self):
        os.environ["ML_LOCAL_AI"] = "local"
        with patch.object(ai, "request_model") as model:
            r = await ai.analyze("a" * 39999)
            model.assert_not_called()
            self.assertTrue(r.warnings)


class Endpoint(unittest.TestCase):
    setUp = test_api.ApiTests.setUp

    def test_permissions_and_read_only(self):
        path = "/api/v1/documents/analyze"

        def send(t):
            return self.client.post(path, json={"text": t})

        self.assertEqual(send(SAMPLE).status_code, 401)
        test_api.ApiTests.register_admin(self)
        self.assertEqual(send("  ").status_code, 422)
        self.assertEqual(send("a" * 40001).status_code, 422)
        with patch.dict(os.environ, ML_LOCAL_AI=""):
            self.assertEqual(
                send(SAMPLE).json()["fields"]["invoice"]["value"], "INV-5003"
            )
        self.assertEqual(self.client.get("/api/v1/invoices").json()["total"], 0)
        del self.client.headers["X-MatchLedger"]
        self.assertEqual(send(SAMPLE).status_code, 403)
