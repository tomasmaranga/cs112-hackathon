"""Stand-ins for Person C's functions. Same signatures as the agreed contract.

When Person C lands `degree.py` (degree_check) and `sources.py` (get_rating),
app.py picks those up automatically and these are unused.
"""


def degree_check(course_code):
    return {
        "counts_toward": "CS elective",
        "left": 1,
        "needed": 2,
        "prereqs_met": True,
        "missing_prereqs": [],
        "already_taken": False,
        "stub": True,
    }


def get_rating(professor):
    if not professor:
        return None
    return {
        "rating": 4.2,
        "difficulty": 3.1,
        "would_take_again": 0.85,
        "source": "RateMyProfessor",
        "stub": True,
    }
