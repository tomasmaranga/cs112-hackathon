"""Unit tests for Person C's pure Python modules (`degree.py` and `sources.py`)."""
import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import degree
import sources


class DegreeEngineTests(unittest.TestCase):
    def test_normalize_course_code(self):
        self.assertEqual(degree.normalize_course_code("cs 112"), "CS 112")
        self.assertEqual(degree.normalize_course_code("COMP-0112"), "CS 112")
        self.assertEqual(degree.normalize_course_code("comp15"), "CS 15")
        self.assertEqual(degree.normalize_course_code("Math 0042"), "MATH 42")
        self.assertEqual(degree.normalize_course_code("not a course"), "")

    def test_cs_elective_fit_and_prereqs_met(self):
        fit = degree.degree_check("CS 112")
        self.assertEqual(fit, {
            "counts_toward": "CS elective",
            "left": 4,
            "needed": 5,
            "prereqs_met": True,
            "missing_prereqs": [],
            "already_taken": False,
        })

    def test_comp_alias_matches_cs(self):
        self.assertEqual(degree.degree_check("COMP-0112"), degree.degree_check("CS 112"))

    def test_cs_core_and_or_prereqs(self):
        fit = degree.degree_check("CS 160")
        self.assertEqual(fit["counts_toward"], "CS core")
        self.assertEqual(fit["left"], 2)
        self.assertEqual(fit["needed"], 5)
        self.assertTrue(fit["prereqs_met"])
        self.assertFalse(fit["already_taken"])

    def test_missing_prereqs(self):
        fit = degree.degree_check("CS 117")
        self.assertEqual(fit["counts_toward"], "CS elective")
        self.assertFalse(fit["prereqs_met"])
        self.assertEqual(fit["missing_prereqs"], ["CS 112"])
        self.assertFalse(fit["already_taken"])

    def test_already_taken(self):
        fit = degree.degree_check("CS 40")
        self.assertTrue(fit["already_taken"])
        self.assertEqual(fit["counts_toward"], "CS core")
        self.assertTrue(fit["prereqs_met"])

    def test_math_core_and_elective(self):
        analysis = degree.degree_check("MATH 135")
        self.assertEqual(analysis["counts_toward"], "Math core")
        self.assertEqual(analysis["left"], 3)
        self.assertEqual(analysis["needed"], 5)
        self.assertTrue(analysis["prereqs_met"])

        analysis_2 = degree.degree_check("MATH 136")
        self.assertFalse(analysis_2["prereqs_met"])
        self.assertEqual(analysis_2["missing_prereqs"], ["MATH 135"])

        prob = degree.degree_check("MATH 165")
        self.assertEqual(prob["counts_toward"], "Math elective")
        self.assertEqual(prob["left"], 3)
        self.assertEqual(prob["needed"], 4)
        self.assertTrue(prob["prereqs_met"])

    def test_unrelated_course(self):
        fit = degree.degree_check("BIO 13")
        self.assertIsNone(fit["counts_toward"])
        self.assertIsNone(fit["left"])
        self.assertIsNone(fit["needed"])
        self.assertTrue(fit["prereqs_met"])
        self.assertEqual(fit["missing_prereqs"], [])
        self.assertFalse(fit["already_taken"])

    def test_full_category_does_not_count_for_new_course(self):
        # CS math foundation needs 2 and already has CS 61 + MATH 70
        fit = degree.degree_check("MATH 72")
        self.assertIsNone(fit["counts_toward"])
        self.assertFalse(fit["already_taken"])

    def test_schedule_conflict_and_recommend(self):
        self.assertTrue(degree.schedules_conflict(
            ["MoWe 10:30AM–11:45AM"],
            ["MoWeFr 10:30AM–11:20AM"],
        ))
        self.assertFalse(degree.schedules_conflict(
            ["MoWe 10:30AM–11:45AM"],
            ["TuTh 10:30AM–11:45AM"],
        ))

        fake_ratings = {
            "Kim Ruane": {"rating": 4.9, "difficulty": 3.3, "would_take_again": 0.96, "source": "RateMyProfessor"},
            "Eric Quinto": {"rating": 4.7, "difficulty": 3.4, "would_take_again": 0.92, "source": "RateMyProfessor"},
            "Fahad Dogar": {"rating": 4.2, "difficulty": 3.5, "would_take_again": 0.84, "source": "RateMyProfessor"},
        }
        recs = degree.recommend(
            current_schedule=["MoWe 10:30AM–11:45AM"],
            rating_fn=fake_ratings.get,
            limit=5,
        )
        rec_codes = [r["code"] for r in recs]
        # CS 112 and MATH 135 overlap MoWe 10:30AM-11:45AM, so they are excluded.
        self.assertNotIn("CS 112", rec_codes)
        self.assertNotIn("MATH 135", rec_codes)
        # Kim Ruane (4.9, prereqs met) should rank at the top.
        self.assertEqual(rec_codes[0], "MATH 145")


class SourcesCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "cache.db")

    def tearDown(self):
        self.tmp.cleanup()

    def test_sqlite_cache_schema_and_roundtrip(self):
        sample = {"rating": 4.5, "difficulty": 3.0, "would_take_again": 0.9, "source": "RateMyProfessor"}
        sources.set_cached("ratemyprofessor", "ming chow", sample, db_path=self.db_path)

        got = sources.get_cached("ratemyprofessor", "ming chow", db_path=self.db_path)
        self.assertEqual(got, sample)

        # Verify exact table name and columns from spec
        with sqlite3.connect(self.db_path) as conn:
            cols = [row[1] for row in conn.execute("PRAGMA table_info(cache)").fetchall()]
        self.assertEqual(cols, ["source", "key", "json", "fetched_at"])

    def test_ttl_expiration(self):
        sample = {"rating": 4.0, "difficulty": 3.0, "would_take_again": 0.8, "source": "RateMyProfessor"}
        sources.set_cached("ratemyprofessor", "old prof", sample, db_path=self.db_path, fetched_at=100.0)
        self.assertIsNone(sources.get_cached("ratemyprofessor", "old prof", db_path=self.db_path, ttl_seconds=60))

    def test_live_fetch_parses_and_caches_in_sqlite(self):
        mock_graphql = {
            "data": {
                "newSearch": {
                    "teachers": {
                        "edges": [
                            {
                                "node": {
                                    "firstName": "Fahad",
                                    "lastName": "Dogar",
                                    "department": "Computer Science",
                                    "avgRating": 4.3,
                                    "avgDifficulty": 3.4,
                                    "numRatings": 28,
                                    "wouldTakeAgainPercent": 85.0,
                                }
                            }
                        ]
                    }
                }
            }
        }

        class FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps(mock_graphql).encode("utf-8")

        with patch("sources.urllib.request.urlopen", return_value=FakeResp()) as mock_open:
            first = sources.get_rating("Dogar, Fahad", db_path=self.db_path, allow_seed=False)
            second = sources.get_rating("Prof. Fahad Dogar", db_path=self.db_path, allow_seed=False)

        self.assertEqual(mock_open.call_count, 1)
        expected = {
            "rating": 4.3,
            "difficulty": 3.4,
            "would_take_again": 0.85,
            "source": "RateMyProfessor",
        }
        self.assertEqual(first, expected)
        self.assertEqual(second, expected)

    def test_negative_would_take_again_becomes_none(self):
        node = sources._pick_teacher_node(
            [{"node": {"firstName": "Test", "lastName": "Prof", "avgRating": 4.0, "avgDifficulty": 3.0, "numRatings": 5, "wouldTakeAgainPercent": -1}}],
            "test prof",
        )
        self.assertIsNotNone(node)
        with patch("sources.urllib.request.urlopen") as mock_open:
            class FakeResp:
                def __enter__(self):
                    return self
                def __exit__(self, *args):
                    return False
                def read(self):
                    return json.dumps({"data": {"newSearch": {"teachers": {"edges": [{"node": node}]}}}}).encode("utf-8")
            mock_open.return_value = FakeResp()
            res = sources.fetch_rmp_live("Test Prof")
        self.assertIsNone(res["would_take_again"])

    def test_seed_fallback_when_live_unavailable(self):
        with patch("sources.fetch_rmp_live", side_effect=OSError("offline")):
            res = sources.get_rating("Ming Chow", db_path=self.db_path, allow_live=True, allow_seed=True)
        self.assertIsNotNone(res)
        self.assertEqual(res["source"], "RateMyProfessor")
        self.assertEqual(res["rating"], 3.9)

    def test_unknown_professor_returns_none(self):
        self.assertIsNone(sources.get_rating("Jane Example", db_path=self.db_path, allow_live=False))
        self.assertIsNone(sources.get_rating("", db_path=self.db_path, allow_live=False))


if __name__ == "__main__":
    unittest.main()
