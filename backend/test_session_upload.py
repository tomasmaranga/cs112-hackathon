"""Tests for majors catalog, degree sheet parser, and session persistence."""
import os
import tempfile
import unittest
from unittest.mock import patch

import app as backend_app
import sessions
from majors_catalog import list_majors, load_major
from sheet_parser import parse_degree_sheet

SAMPLE_AUDIT_TEXT = """
PROGRAM CODE: COMP-BSCS CATALOG YEAR: FA2024
Huang, Brandon K
FA24 CS 0011-01 4.0 A Intro Computer Science
SP25 CS 0015-01 4.0 A Data Structures
FA25 CS 0040-01 5.0 B+ Mach Struc & Programming
FA26 CS 0105-01 4.0 IP Programming Languages
FA26 CS 0112-01 3.0 IP Networks
SELECT FROM: CS 0170,0097,0098
"""


class SessionUploadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_cache.db")
        os.environ["CACHE_DB_PATH"] = self.db_path
        self.client = backend_app.app.test_client()

    def tearDown(self):
        os.environ.pop("CACHE_DB_PATH", None)
        self.tmp.cleanup()

    def test_majors_catalog_has_comp_bscs_2028(self):
        majors = list_majors()
        ids = {m["id"] for m in majors}
        self.assertIn("comp_bscs_2028", ids)
        bscs = load_major("comp_bscs_2028")
        self.assertIsNotNone(bscs)
        self.assertTrue(len(bscs["requirements"]) >= 5)

    def test_regex_fallback_splits_taken_and_in_progress(self):
        with patch("sheet_parser.is_configured", return_value=False):
            parsed = parse_degree_sheet(SAMPLE_AUDIT_TEXT)
        taken_codes = [c["code"] for c in parsed["taken_courses"]]
        ip_codes = [c["code"] for c in parsed["in_progress_courses"]]
        self.assertEqual(taken_codes, ["CS 11", "CS 15", "CS 40"])
        self.assertEqual(ip_codes, ["CS 105", "CS 112"])
        self.assertNotIn("CS 170", taken_codes)
        self.assertEqual(parsed["suggested_major_id"], "comp_bscs_2028")

    def test_session_lifecycle(self):
        sess0 = self.client.get("/api/session").get_json()
        self.assertFalse(sess0["active"])

        confirm = self.client.post(
            "/api/session/confirm",
            json={
                "student": {"name": "Brandon"},
                "major_id": "comp_bscs_2028",
                "taken_courses": ["CS 11", "CS 15", "CS 40"],
                "in_progress_courses": ["CS 105"],
            },
        )
        self.assertEqual(confirm.status_code, 200)
        self.assertTrue(confirm.get_json()["ok"])

        sess1 = self.client.get("/api/session").get_json()
        self.assertTrue(sess1["active"])
        self.assertEqual(sess1["session"]["student"]["name"], "Brandon")
        self.assertEqual(sess1["session"]["taken_courses"], ["CS 11", "CS 15", "CS 40"])

        summary = self.client.get("/api/session/summary").get_json()
        self.assertEqual(summary["major_id"], "comp_bscs_2028")
        self.assertEqual(summary["taken_count"], 3)
        self.assertEqual(summary["in_progress_count"], 1)
        cs_core = next(r for r in summary["requirements"] if r["category"] == "CS Core")
        self.assertEqual(cs_core["satisfied_count"], 4)  # CS 11, 15, 40 + IP CS 105

        cleared = self.client.delete("/api/session")
        self.assertEqual(cleared.status_code, 200)
        self.assertFalse(self.client.get("/api/session").get_json()["active"])

    def test_enrich_shows_setup_sidebar_before_session(self):
        html = "<html><body><h1>Class Search New</h1></body></html>"
        res = self.client.post("/enrich", data=html, content_type="text/html")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Upload Degree Sheet", res.data)
        self.assertIn(b"Confirm Your Courses", res.data)

    def _confirm_other_user(self):
        other = backend_app.app.test_client()
        res = other.post(
            "/api/session/confirm",
            json={
                "student": {"name": "Brandon"},
                "major_id": "comp_bscs_2028",
                "taken_courses": ["CS 11", "CS 15"],
                "in_progress_courses": [],
            },
        )
        return res.get_json()["session"]["session_id"]

    def test_enrich_never_uses_another_users_session(self):
        other_sid = self._confirm_other_user()
        anon = backend_app.app.test_client()
        html = "<html><body><h1>CS 40 Machine Structure</h1></body></html>"

        # No cookie and no session_id: setup form, not Brandon's sheet.
        res = anon.post("/enrich?course=CS+40", data=html, content_type="text/html")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Upload Degree Sheet", res.data)
        self.assertNotIn(b"Brandon", res.data)

        # session_id=none (what copilot.js sends for a new browser): same.
        res = anon.post("/enrich?course=CS+40&session_id=none", data=html, content_type="text/html")
        self.assertIn(b"Upload Degree Sheet", res.data)

        # Passing your own session_id (as copilot.js does) uses that session.
        res = anon.post(f"/enrich?course=CS+40&session_id={other_sid}", data=html, content_type="text/html")
        self.assertIn(b"CS Core", res.data)

    def test_reset_without_session_deletes_nothing(self):
        other_sid = self._confirm_other_user()
        anon = backend_app.app.test_client()

        anon.delete("/api/session")
        anon.post("/enrich?action=reset&session_id=none", data="", content_type="text/html")
        anon.post("/enrich?action=reset", data="", content_type="text/html")

        self.assertIsNotNone(sessions.get_session(other_sid, db_path=self.db_path))

    def test_session_endpoints_ignore_other_users(self):
        self._confirm_other_user()
        anon = backend_app.app.test_client()
        self.assertFalse(anon.get("/api/session").get_json()["active"])
        self.assertEqual(anon.get("/api/session/summary").status_code, 404)

if __name__ == "__main__":
    unittest.main()
