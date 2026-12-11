"""End-to-end tests for redeem.py (stdlib unittest + Flask test client).

Run:  python -m unittest test_redeem -v
"""
import os
import re
import sqlite3
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

_TMP = tempfile.mkdtemp(prefix="redeem-test-")
_DUMMY = os.path.join(_TMP, "dummy-product.zip")
_DUMMY_BYTES = b"PK\x03\x04 dummy product bytes for redeem tests"
with open(_DUMMY, "wb") as fh:
    fh.write(_DUMMY_BYTES)

os.environ["ADMIN_KEY"] = "test-admin-key"
os.environ["REDEEM_DB_PATH"] = os.path.join(_TMP, "test-redeem.db")
os.environ["DOWNLOAD_FILE_PATH"] = _DUMMY
os.environ["DOWNLOAD_FILENAME"] = "dummy-product.zip"

from flask import Flask  # noqa: E402
import redeem  # noqa: E402

CODE_RE = re.compile(r"^ORCN-[A-Z2-9]{6}-[A-Z2-9]{6}$")
ADMIN = {"X-Admin-Key": "test-admin-key"}


class RedeemFlowTests(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        redeem.register(app)
        self.client = app.test_client()
        conn = sqlite3.connect(os.environ["REDEEM_DB_PATH"])
        for table in ("redeem_codes", "redeem_logs", "download_tokens"):
            conn.execute(f"DELETE FROM {table}")
        conn.commit()
        conn.close()

    # -- helpers -----------------------------------------------------------
    def batch(self, **body):
        resp = self.client.post("/admin/redeem/codes/batch", json=body,
                                headers=ADMIN)
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))
        return resp.get_json()["codes"]

    def redeem(self, code, **extra):
        payload = {"code": code}
        payload.update(extra)
        return self.client.post("/redeem", json=payload)

    def sql(self, statement, params=()):
        conn = sqlite3.connect(os.environ["REDEEM_DB_PATH"])
        try:
            conn.execute(statement, params)
            conn.commit()
        finally:
            conn.close()

    # -- tests -------------------------------------------------------------
    def test_admin_requires_key(self):
        resp = self.client.post("/admin/redeem/codes/batch",
                                json={"count": 1})
        self.assertEqual(resp.status_code, 401)
        resp = self.client.post("/admin/redeem/codes/batch",
                                json={"count": 1},
                                headers={"X-Admin-Key": "wrong"})
        self.assertEqual(resp.status_code, 401)
        resp = self.client.get("/admin/redeem/codes")
        self.assertEqual(resp.status_code, 401)

    def test_batch_create_format(self):
        codes = self.batch(count=3, expires_days=30)
        self.assertEqual(len(codes), 3)
        self.assertEqual(len(set(codes)), 3)
        for code in codes:
            self.assertRegex(code, CODE_RE)

    def test_redeem_and_download(self):
        code = self.batch(count=1)[0]
        resp = self.redeem(code, order_no="TEST-001")
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))
        data = resp.get_json()
        self.assertTrue(data["ok"])
        self.assertTrue(data["download_url"].startswith("/download/"))
        dl = self.client.get(data["download_url"])
        self.assertEqual(dl.status_code, 200)
        self.assertEqual(dl.get_data(), _DUMMY_BYTES)
        self.assertIn("dummy-product.zip",
                      dl.headers.get("Content-Disposition", ""))

    def test_reuse_rejected(self):
        code = self.batch(count=1)[0]
        first = self.redeem(code)
        self.assertEqual(first.status_code, 200)
        second = self.redeem(code)
        self.assertEqual(second.status_code, 409)
        self.assertIn("已使用", second.get_json()["error"])

    def test_unknown_code(self):
        resp = self.redeem("ORCN-AAAAAA-AAAAAA")
        self.assertEqual(resp.status_code, 404)
        self.assertIn("不存在", resp.get_json()["error"])

    def test_expired_code(self):
        code = self.batch(count=1, expires_days=1)[0]
        self.sql("UPDATE redeem_codes SET expires_at = ? WHERE code = ?",
                 (time.time() - 1, code))
        resp = self.redeem(code)
        self.assertEqual(resp.status_code, 410)
        self.assertIn("已过期", resp.get_json()["error"])

    def test_disabled_and_reenable(self):
        code = self.batch(count=1)[0]
        resp = self.client.post(f"/admin/redeem/codes/{code}/toggle",
                                json={"enabled": False}, headers=ADMIN)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.get_json()["enabled"])
        denied = self.redeem(code)
        self.assertEqual(denied.status_code, 403)
        self.assertIn("已禁用", denied.get_json()["error"])
        resp = self.client.post(f"/admin/redeem/codes/{code}/toggle",
                                json={"enabled": True}, headers=ADMIN)
        self.assertTrue(resp.get_json()["enabled"])
        ok = self.redeem(code)
        self.assertEqual(ok.status_code, 200)

    def test_download_limit(self):
        code = self.batch(count=1)[0]
        url = self.redeem(code).get_json()["download_url"]
        for _ in range(3):
            self.assertEqual(self.client.get(url).status_code, 200)
        fourth = self.client.get(url)
        self.assertEqual(fourth.status_code, 410)

    def test_download_token_expiry(self):
        code = self.batch(count=1)[0]
        url = self.redeem(code).get_json()["download_url"]
        self.sql("UPDATE download_tokens SET expires_at = ?",
                 (time.time() - 1,))
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 410)

    def test_export_csv(self):
        codes = self.batch(count=2, order_no="ORD-100")
        self.redeem(codes[0], order_no="ORD-100")
        resp = self.client.get("/admin/redeem/export.csv", headers=ADMIN)
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertIn(codes[0], body)
        self.assertIn(codes[1], body)
        self.assertIn("ORD-100", body)
        self.assertIn("已使用", body)
        # Logs recorded the successful redemption.
        logs = self.client.get("/admin/redeem/logs",
                               headers=ADMIN).get_json()["logs"]
        self.assertTrue(any(l["result"] == "success" for l in logs))


if __name__ == "__main__":
    unittest.main()
