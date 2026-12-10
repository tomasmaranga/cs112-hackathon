"""Seat Pulse: a history of SIS section status (Open / Waitlist / Closed).

Every SIS class search returns the status of every section. copilot.js forwards
a slim copy of that list here (via /enrich?action=observe), and we store one
snapshot row whenever a section's status changes. Over time that answers
"how fast does this section fill?", which SIS itself never shows.

Tables (in the shared cache.db):
  sections(term, class_num, course_code, section_num, component, instructor,
           first_seen, last_seen)
  snapshots(term, class_num, status, seen_at, source)   -- one row per change

CLI:
  python seats.py seed      load mock history for the demo (samples/search_cs_2272.json)
  python seats.py show CS 40
"""
import json
import os
import sqlite3
import sys
import time
from contextlib import closing

from parse import normalize_code

_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(_HERE, "cache.db")
SAMPLE_PATH = os.path.join(_HERE, "samples", "search_cs_2272.json")

STATUS_LABEL = {"O": "Open", "W": "Waitlist", "C": "Closed"}
DAY = 24 * 60 * 60


def _connect(db_path=None):
    target = db_path or os.environ.get("CACHE_DB_PATH") or DEFAULT_DB_PATH
    conn = sqlite3.connect(target, timeout=5.0)
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS sections (
            term TEXT NOT NULL,
            class_num TEXT NOT NULL,
            course_code TEXT NOT NULL,
            section_num TEXT,
            component TEXT,
            instructor TEXT,
            first_seen REAL NOT NULL,
            last_seen REAL NOT NULL,
            PRIMARY KEY (term, class_num)
        );
        CREATE INDEX IF NOT EXISTS sections_by_course ON sections(course_code, term);
        CREATE TABLE IF NOT EXISTS snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            term TEXT NOT NULL,
            class_num TEXT NOT NULL,
            status TEXT NOT NULL,
            seen_at REAL NOT NULL,
            source TEXT NOT NULL DEFAULT 'live'
        );
        CREATE INDEX IF NOT EXISTS snapshots_by_section ON snapshots(term, class_num, seen_at);
        """
    )
    return conn


def flatten_search_results(data):
    """Raw getSearchresultsAll3 JSON -> list of slim section dicts.

    copilot.js does the same flattening in the browser before posting, so the
    backend only ever receives this shape.
    """
    out = []
    for course in (data or {}).get("searchResults") or []:
        code = normalize_code(course.get("course_num") or "")
        for sect in course.get("sections") or []:
            for comp in sect.get("components") or []:
                locs = comp.get("locations") or []
                out.append({
                    "class_num": str(comp.get("class_num") or ""),
                    "course": code,
                    "section": comp.get("section_num") or "",
                    "component": comp.get("component") or "",
                    "status": comp.get("status") or "",
                    "instructor": (locs[0].get("instructor") if locs else "") or "",
                })
    return out


def ingest(term, sections, now=None, source="live", db_path=None):
    """Record a batch of observed sections. Returns how many status changes were stored."""
    now = time.time() if now is None else now
    term = str(term or "").strip()
    if not term:
        return 0
    changes = 0
    with closing(_connect(db_path)) as conn, conn:
        for s in sections or []:
            class_num = str(s.get("class_num") or "").strip()
            status = (s.get("status") or "").strip().upper()[:1]
            code = normalize_code(s.get("course") or "")
            if not class_num or not code or status not in STATUS_LABEL:
                continue
            conn.execute(
                """
                INSERT INTO sections (term, class_num, course_code, section_num, component,
                                      instructor, first_seen, last_seen)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(term, class_num) DO UPDATE SET
                    course_code=excluded.course_code, section_num=excluded.section_num,
                    component=excluded.component, instructor=excluded.instructor,
                    last_seen=MAX(sections.last_seen, excluded.last_seen)
                """,
                (term, class_num, code, (s.get("section") or "")[:20],
                 (s.get("component") or "")[:40], (s.get("instructor") or "")[:200], now, now),
            )
            row = conn.execute(
                "SELECT status FROM snapshots WHERE term=? AND class_num=? "
                "AND seen_at <= ? ORDER BY seen_at DESC, id DESC LIMIT 1",
                (term, class_num, now),
            ).fetchone()
            if row is None or row[0] != status:
                conn.execute(
                    "INSERT INTO snapshots (term, class_num, status, seen_at, source) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (term, class_num, status, now, source),
                )
                changes += 1
    return changes


def _ago(seconds):
    if seconds < 3600:
        return "just now"
    if seconds < DAY:
        return f"{int(seconds // 3600)}h ago"
    days = int(seconds // DAY)
    return "1 day ago" if days == 1 else f"{days} days ago"


def course_pulse(course_code, term=None, now=None, db_path=None):
    """Status + history for every observed section of a course.

    Returns {"term", "sections": [...], "headline", "mock"} or None if we have
    never seen the course. Each section has its current status and a short
    human summary of its history ("Closed 3 days ago, was open 9 days").
    """
    now = time.time() if now is None else now
    code = normalize_code(course_code or "")
    if not code:
        return None
    with closing(_connect(db_path)) as conn:
        if term is None:
            row = conn.execute(
                "SELECT term FROM sections WHERE course_code=? ORDER BY last_seen DESC LIMIT 1",
                (code,),
            ).fetchone()
            if row is None:
                return None
            term = row[0]
        rows = conn.execute(
            "SELECT class_num, section_num, component, instructor FROM sections "
            "WHERE course_code=? AND term=? ORDER BY component, section_num",
            (code, term),
        ).fetchall()
        sections = []
        any_mock = False
        for class_num, section_num, component, instructor in rows:
            hist = conn.execute(
                "SELECT status, seen_at, source FROM snapshots WHERE term=? AND class_num=? "
                "ORDER BY seen_at, id",
                (term, class_num),
            ).fetchall()
            if not hist:
                continue
            any_mock = any_mock or any(src == "mock" for _, _, src in hist)
            status, since, _ = hist[-1]
            note = ""
            open_days = None
            if status in ("C", "W"):
                opened = next((t for st, t, _ in hist if st == "O"), None)
                note = f"{STATUS_LABEL[status]} {_ago(now - since)}"
                if opened is not None and opened < since:
                    days = open_days = max(1, round((since - opened) / DAY))
                    note += f", was open {days} day{'s' if days != 1 else ''}"
            elif len(hist) > 1:
                note = f"Reopened {_ago(now - since)}"
            sections.append({
                "class_num": class_num,
                "section": section_num,
                "component": component,
                "instructor": instructor,
                "status": status,
                "status_label": STATUS_LABEL.get(status, status),
                "note": note,
                "open_days": open_days,
                "history": [{"status": st, "at": t} for st, t, _ in hist],
            })
    if not sections:
        return None
    full = [s for s in sections if s["status"] in ("C", "W")]
    fast = [s for s in full if s["open_days"] is not None and s["open_days"] <= 7]
    if not full:
        headline = "All sections open"
    elif len(full) == len(sections):
        headline = "Every section is full or waitlisted"
    else:
        headline = f"{len(full)} of {len(sections)} sections full or waitlisted"
    if fast:
        headline += " · fills fast"
    return {"course": code, "term": term, "sections": sections,
            "headline": headline, "mock": any_mock}


def seed_mock(now=None, db_path=None, sample_path=SAMPLE_PATH):
    """Load the sample search as 'today' and invent earlier snapshots so the
    demo has history: sections that are full today were open 2 weeks ago and
    filled on a believable day. Re-running is harmless."""
    now = time.time() if now is None else now
    with open(sample_path, encoding="utf-8") as f:
        sections = flatten_search_results(json.load(f))
    term = "2272"
    # Two weeks ago everything was open.
    opened = [dict(s, status="O") for s in sections]
    ingest(term, opened, now=now - 14 * DAY, source="mock", db_path=db_path)
    # Sections that are full now filled at different speeds (stable per class_num).
    for s in sections:
        if s["status"] in ("C", "W"):
            fill_day = 3 + int(s["class_num"]) % 9          # filled 3..11 days ago
            ingest(term, [s], now=now - fill_day * DAY, source="mock", db_path=db_path)
    # Today's real snapshot.
    return ingest(term, sections, now=now, source="mock", db_path=db_path)


def _main(argv):
    if len(argv) >= 2 and argv[1] == "seed":
        seed_mock()
        print("Seeded mock Seat Pulse history from", SAMPLE_PATH)
        return 0
    if len(argv) >= 3 and argv[1] == "show":
        print(json.dumps(course_pulse(" ".join(argv[2:])), indent=2))
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
