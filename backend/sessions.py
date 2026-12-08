"""SQLite-backed user session store for parsed degree sheets."""
import json
import os
import sqlite3
import time
import uuid

from degree import normalize_course_code
from majors_catalog import load_major

_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(_HERE, "cache.db")
SESSION_COOKIE_NAME = "copilot_session"


def _connect(db_path=None):
    target = db_path or os.environ.get("CACHE_DB_PATH") or DEFAULT_DB_PATH
    parent = os.path.dirname(target)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(target, timeout=5.0)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sessions (
            session_id TEXT PRIMARY KEY,
            student_json TEXT NOT NULL,
            taken_courses_json TEXT NOT NULL,
            in_progress_json TEXT NOT NULL,
            major_id TEXT NOT NULL,
            updated_at REAL NOT NULL
        )
        """
    )
    return conn


def _dedupe_courses(courses):
    seen = set()
    out = []
    for raw in courses or []:
        norm = normalize_course_code(str(raw))
        if norm and norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def save_session(
    taken_courses,
    in_progress_courses=None,
    student=None,
    major_id="comp_bscs_2028",
    session_id=None,
    db_path=None,
):
    """Create or update a session in SQLite and return the session dict."""
    sid = session_id or uuid.uuid4().hex
    taken = _dedupe_courses(taken_courses)
    in_prog = _dedupe_courses(in_progress_courses or [])
    student_obj = student or {"name": "Student", "program": major_id, "institution": "Tufts University"}
    now = time.time()

    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO sessions (session_id, student_json, taken_courses_json, in_progress_json, major_id, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                student_json = excluded.student_json,
                taken_courses_json = excluded.taken_courses_json,
                in_progress_json = excluded.in_progress_json,
                major_id = excluded.major_id,
                updated_at = excluded.updated_at
            """,
            (
                sid,
                json.dumps(student_obj),
                json.dumps(taken),
                json.dumps(in_prog),
                major_id or "comp_bscs_2028",
                now,
            ),
        )
    return get_session(sid, db_path=db_path)


def get_session(session_id, db_path=None):
    """Load a session by ID, or None if missing."""
    if not session_id:
        return None
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT session_id, student_json, taken_courses_json, in_progress_json, major_id, updated_at "
            "FROM sessions WHERE session_id = ?",
            (session_id,),
        ).fetchone()
    if not row:
        return None
    sid, student_json, taken_json, in_prog_json, major_id, updated_at = row
    return {
        "session_id": sid,
        "student": json.loads(student_json),
        "taken_courses": json.loads(taken_json),
        "in_progress_courses": json.loads(in_prog_json),
        "major_id": major_id,
        "updated_at": updated_at,
    }


def get_latest_session(db_path=None):
    """Return the most recently updated session (used when proxy calls /enrich without cookies)."""
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT session_id FROM sessions ORDER BY updated_at DESC LIMIT 1"
        ).fetchone()
    return get_session(row[0], db_path=db_path) if row else None


def delete_session(session_id, db_path=None):
    """Remove a session from SQLite."""
    if not session_id:
        return
    with _connect(db_path) as conn:
        conn.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))


def build_degree_sheet_for_session(session, include_in_progress=True):
    """Combine a user session's verified courses with the selected major's requirements."""
    major = load_major(session.get("major_id")) or load_major("comp_bscs_2028")
    taken = list(session.get("taken_courses") or [])
    if include_in_progress:
        for c in session.get("in_progress_courses") or []:
            if c not in taken:
                taken.append(c)

    student = dict(session.get("student") or {})
    if major and not student.get("program"):
        student["program"] = major.get("name")

    return {
        "student": student,
        "taken_courses": taken,
        "in_progress_courses": list(session.get("in_progress_courses") or []),
        "requirements": (major or {}).get("requirements") or [],
        "prereqs": (major or {}).get("prereqs") or {},
    }
