import json
import os
import shutil
import tempfile
import unittest

import seats

DAY = seats.DAY


class SeatPulseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, "cache.db")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_flatten_sample(self):
        with open(seats.SAMPLE_PATH, encoding="utf-8") as f:
            rows = seats.flatten_search_results(json.load(f))
        lb = next(r for r in rows if r["class_num"] == "20512")
        self.assertEqual(lb["course"], "CS 11")
        self.assertEqual(lb["status"], "C")
        self.assertEqual(lb["section"], "LB-LAB")

    def test_only_changes_are_stored(self):
        s = [{"class_num": "1", "course": "CS-0040", "section": "01-LEC", "status": "O"}]
        self.assertEqual(seats.ingest("2272", s, now=1000, db_path=self.db), 1)
        self.assertEqual(seats.ingest("2272", s, now=2000, db_path=self.db), 0)
        s[0]["status"] = "W"
        self.assertEqual(seats.ingest("2272", s, now=3000, db_path=self.db), 1)

    def test_bad_rows_are_ignored(self):
        bad = [{"class_num": "", "course": "CS 40", "status": "O"},
               {"class_num": "2", "course": "nonsense", "status": "O"},
               {"class_num": "3", "course": "CS 40", "status": "Z"}]
        self.assertEqual(seats.ingest("2272", bad, now=1, db_path=self.db), 0)
        self.assertEqual(seats.ingest("", [{"class_num": "1", "course": "CS 40", "status": "O"}], db_path=self.db), 0)

    def test_pulse_reports_fill_time(self):
        now = 100 * DAY
        s = {"class_num": "9", "course": "CS 105", "section": "RA-RCT", "status": "O"}
        seats.ingest("2272", [s], now=now - 10 * DAY, db_path=self.db)
        seats.ingest("2272", [dict(s, status="W")], now=now - 4 * DAY, db_path=self.db)
        p = seats.course_pulse("CS-0105", now=now, db_path=self.db)
        self.assertEqual(p["term"], "2272")
        sec = p["sections"][0]
        self.assertEqual(sec["status_label"], "Waitlist")
        self.assertEqual(sec["note"], "Waitlist 4 days ago, was open 6 days")
        self.assertIn("fills fast", p["headline"])
        self.assertFalse(p["mock"])

    def test_unknown_course(self):
        self.assertIsNone(seats.course_pulse("CS 999", db_path=self.db))

    def test_seed_mock(self):
        seats.seed_mock(now=50 * DAY, db_path=self.db)
        seats.seed_mock(now=50 * DAY, db_path=self.db)  # idempotent enough
        p = seats.course_pulse("CS 11", now=50 * DAY, db_path=self.db)
        self.assertTrue(p["mock"])
        by_sec = {s["section"]: s for s in p["sections"]}
        self.assertEqual(by_sec["LA-LAB"]["status"], "O")
        self.assertEqual(by_sec["LB-LAB"]["status"], "C")
        self.assertIn("was open", by_sec["LB-LAB"]["note"])
        self.assertEqual(p["headline"].split(" ·")[0], "2 of 4 sections full or waitlisted")


class ObserveEndpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["CACHE_DB_PATH"] = os.path.join(self.tmp, "cache.db")
        import app as backend_app
        self.client = backend_app.app.test_client()

    def tearDown(self):
        os.environ.pop("CACHE_DB_PATH", None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_observe_then_pulse(self):
        body = {"sections": [{"class_num": "20258", "course": "CS 40", "section": "01-LEC",
                              "component": "Lecture", "status": "O", "instructor": "Megan Monroe"}]}
        r = self.client.post("/enrich?action=observe&term=2272", json=body)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_data(as_text=True), "ok 1")
        self.assertEqual(seats.course_pulse("CS 40")["sections"][0]["status"], "O")

    def test_observe_rejects_garbage(self):
        r = self.client.post("/enrich?action=observe&term=2272", data="nope")
        self.assertEqual(r.status_code, 400)


if __name__ == "__main__":
    unittest.main()
