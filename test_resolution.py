"""Exercise the three laptop scenarios through the authenticated API."""

import unittest

import main
import test_api

API = "/api/v1"


class ResolutionTests(unittest.TestCase):
    setUp = test_api.ApiTests.setUp
    register_admin = test_api.ApiTests.register_admin

    def upload(self, filename):
        response = self.client.post(
            API + "/batches",
            content=(main.ROOT / "demo" / filename).read_bytes(),
            headers={"Content-Type": "text/csv"},
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def invoice(self, name, batch=None):
        params = {"q": name}
        if batch is not None:
            params["batch"] = batch
        result = self.client.get(API + "/invoices", params=params)
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()["items"][0]

    def approve(self, batch, line=0):
        return self.client.post(
            f"{API}/batches/{batch}/reviews/{line}",
            json={"status": "Approved", "revision": 0},
        )

    def test_corrected_bill_keeps_original_and_restarts_review(self):
        self.register_admin()
        original = self.upload("phase5-first.csv")
        url = f"{API}/invoices/{original}/0/correction"
        data = dict(
            invoice="INV-LAP-CORRECT",
            reason="Supplier reduced the bill to 90 units",
            revision=0,
            lines=[dict(billed=90, rate_paise=5000000)],
        )
        result = self.client.post(url, json=data)
        self.assertEqual(result.status_code, 201, result.text)
        replacement = result.json()["batch"]
        archived = self.invoice(data["invoice"], original)
        revised = self.invoice(data["invoice"], replacement)
        self.assertEqual(archived["status"], "Superseded")
        self.assertEqual(archived["replaced_by"], f"{replacement}-0")
        self.assertEqual(archived["items"][0]["billed"], 100)
        self.assertEqual(revised["replaces"], f"{original}-0")
        self.assertEqual(revised["status"], "Pending")
        self.assertFalse(revised["duplicates"])
        self.assertEqual(revised["total"], 450000000)
        self.assertEqual(revised["items"][0]["issues"], [])
        self.assertEqual(self.approve(original).status_code, 409)
        self.assertEqual(self.client.post(url, json=data).status_code, 409)
        self.assertEqual(self.approve(replacement).status_code, 201)
        self.assertEqual(
            self.client.get(API + "/invoices", params={"status": "Superseded"}).json()[
                "total"
            ],
            1,
        )
        self.assertEqual(
            self.client.get(
                API + "/audit", params={"action": "invoice.corrected"}
            ).json()["total"],
            1,
        )

    def test_partial_delivery_updates_match_and_retries_are_idempotent(self):
        self.register_admin()
        batch = self.upload("phase5-first.csv")
        url = f"{API}/invoices/{batch}/1/receipt"
        data = {"line": 0, "reference": "GR-LAP-95", "received": 95}
        self.assertEqual(self.client.post(url, json=data).status_code, 201)
        partial = self.invoice("INV-LAP-DELIVERY")["items"][0]
        self.assertEqual(partial["received"], 95)
        self.assertIn("Short receipt", partial["issues"])
        self.assertEqual(self.client.post(url, json=data).status_code, 201)
        self.assertEqual(
            self.client.post(url, json={**data, "received": 96}).status_code, 409
        )
        self.assertEqual(
            self.client.post(
                url, json={**data, "reference": "GR-LAP-100", "received": 100}
            ).status_code,
            201,
        )
        fixed = self.invoice("INV-LAP-DELIVERY")["items"][0]
        self.assertEqual(fixed["received"], 100)
        self.assertEqual(fixed["original_received"], 90)
        self.assertFalse(fixed["issues"])
        self.assertEqual(
            self.client.get(f"{API}/batches/{batch}").json()[1]["received"], 90
        )
        self.assertEqual(
            self.client.get(
                API + "/audit", params={"action": "receipt.recorded"}
            ).json()["total"],
            2,
        )

    def test_different_invoice_numbers_exceed_available_quantity(self):
        self.register_admin()
        first = self.upload("phase5-first.csv")
        self.assertFalse(self.invoice("INV-LAP-SPLIT-A")["items"][0]["issues"])
        second = self.upload("phase5-second.csv")
        for name in ("INV-LAP-SPLIT-A", "INV-LAP-SPLIT-B"):
            item = self.invoice(name)["items"][0]
            self.assertEqual(item["combined_billed"], 100)
            self.assertIn("Combined billing exceeds supply", item["issues"])
        self.assertEqual(self.approve(first, 2).status_code, 409)
        self.assertEqual(self.approve(second).status_code, 409)
        response = self.client.post(
            f"{API}/invoices/{second}/0/receipt",
            json={"line": 0, "reference": "GR-LAP-SPLIT", "received": 100},
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.assertNotIn(
            "Combined billing exceeds supply",
            self.invoice("INV-LAP-SPLIT-A")["items"][0]["issues"],
        )
        self.assertEqual(self.approve(first, 2).status_code, 201)
        self.assertEqual(self.approve(second).status_code, 201)

    def test_reviewer_cannot_change_source_records(self):
        self.register_admin()
        batch = self.upload("phase5-first.csv")
        account = dict(email="review@example.com", password="a-reviewer-password")
        self.assertEqual(
            self.client.post(
                API + "/users", json={**account, "role": "reviewer"}
            ).status_code,
            201,
        )
        self.assertEqual(
            self.client.post(API + "/auth/login", json=account).status_code, 200
        )
        self.assertEqual(
            self.client.post(
                f"{API}/invoices/{batch}/0/receipt",
                json=dict(line=0, reference="GR-100", received=100),
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                f"{API}/invoices/{batch}/0/correction",
                json=dict(
                    invoice="INV-CORRECT",
                    reason="Revised",
                    revision=0,
                    lines=[dict(billed=90, rate_paise=5000000)],
                ),
            ).status_code,
            403,
        )
