"""External data sources (RateMyProfessor) backed by an SQLite cache (no Flask)."""
import json
import os
import re
import sqlite3
import ssl
import time
import urllib.error
import urllib.request

_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(_HERE, "cache.db")
DEFAULT_SEED_PATH = os.path.join(_HERE, "rmp_seed.json")
DEFAULT_TTL_SECONDS = 7 * 24 * 60 * 60

RMP_GRAPHQL_URL = "https://www.ratemyprofessors.com/graphql"
RMP_AUTH_HEADER = "Basic dGVzdDp0ZXN0"
TUFTS_RMP_SCHOOL_ID = "U2Nob29sLTEwNDA="  # Tufts University (school/1040)

_TEACHER_SEARCH_QUERY = """
query TeacherSearch($query: TeacherSearchQuery!) {
  newSearch {
    teachers(query: $query) {
      edges {
        node {
          firstName
          lastName
          department
          avgRating
          avgDifficulty
          numRatings
          wouldTakeAgainPercent
          school {
            id
            name
          }
        }
      }
    }
  }
}
""".strip()

_TITLE_PREFIX_RE = re.compile(r"^\s*(?:prof\.?|professor|dr\.?)\s+", re.I)


def normalize_professor_name(professor):
    """Normalize names like 'Dogar, Fahad' or 'Prof. Fahad Dogar' -> 'fahad dogar'."""
    name = " ".join((professor or "").split())
    if not name:
        return ""
    name = _TITLE_PREFIX_RE.sub("", name)
    if "," in name:
        parts = [p.strip() for p in name.split(",", 1)]
        if parts[0] and parts[1]:
            name = f"{parts[1]} {parts[0]}"
    return " ".join(name.lower().split())


def _connect(db_path=None):
    target = db_path or os.environ.get("CACHE_DB_PATH") or DEFAULT_DB_PATH
    parent = os.path.dirname(target)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(target, timeout=5.0)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS cache (
            source TEXT NOT NULL,
            key TEXT NOT NULL,
            json TEXT NOT NULL,
            fetched_at REAL NOT NULL,
            PRIMARY KEY (source, key)
        )
        """
    )
    return conn


def get_cached(source, key, db_path=None, ttl_seconds=DEFAULT_TTL_SECONDS):
    """Read a fresh JSON entry from the SQLite `cache` table, or None on miss/stale."""
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT json, fetched_at FROM cache WHERE source = ? AND key = ?",
            (source, key),
        ).fetchone()
    if not row:
        return None
    raw_json, fetched_at = row
    if ttl_seconds is not None and (time.time() - float(fetched_at)) > ttl_seconds:
        return None
    return json.loads(raw_json)


def set_cached(source, key, data, db_path=None, fetched_at=None):
    """Write or update a JSON entry in the SQLite `cache` table."""
    ts = time.time() if fetched_at is None else float(fetched_at)
    payload = json.dumps(data)
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO cache (source, key, json, fetched_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(source, key) DO UPDATE SET
                json = excluded.json,
                fetched_at = excluded.fetched_at
            """,
            (source, key, payload, ts),
        )
        conn.commit()


def _pick_teacher_node(edges, query_key):
    if not edges:
        return None
    query_parts = query_key.split()
    scored = []
    for edge in edges:
        node = (edge or {}).get("node") or {}
        first = (node.get("firstName") or "").strip().lower()
        last = (node.get("lastName") or "").strip().lower()
        full = f"{first} {last}".strip()
        num_ratings = int(node.get("numRatings") or 0)
        if not full or node.get("avgRating") is None:
            continue
        if full == query_key:
            rank = 0
        elif len(query_parts) >= 2 and last == query_parts[-1] and first.startswith(query_parts[0][0]):
            rank = 1
        elif len(query_parts) == 1 and last == query_parts[0]:
            rank = 2
        else:
            continue
        scored.append((rank, 0 if num_ratings > 0 else 1, -num_ratings, node))
    if not scored:
        return None
    scored.sort(key=lambda item: item[:3])
    best = scored[0][3]
    if int(best.get("numRatings") or 0) <= 0:
        return None
    return best


def _ssl_context():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def fetch_rmp_live(professor, school_id=TUFTS_RMP_SCHOOL_ID, timeout=4.0):
    """Query RateMyProfessors GraphQL API for `professor` at Tufts University."""
    query_key = normalize_professor_name(professor)
    if not query_key:
        return None

    body = json.dumps({
        "query": _TEACHER_SEARCH_QUERY,
        "variables": {
            "query": {
                "text": query_key,
                "schoolID": school_id,
            }
        },
    }).encode("utf-8")

    req = urllib.request.Request(
        RMP_GRAPHQL_URL,
        data=body,
        method="POST",
        headers={
            "Authorization": RMP_AUTH_HEADER,
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0 (compatible; SISCourseCopilot/1.0)",
            "Referer": "https://www.ratemyprofessors.com/",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as resp:
        payload = json.loads(resp.read().decode("utf-8"))

    edges = (
        payload.get("data", {})
        .get("newSearch", {})
        .get("teachers", {})
        .get("edges")
        or []
    )
    node = _pick_teacher_node(edges, query_key)
    if not node:
        return None

    wta = node.get("wouldTakeAgainPercent")
    would_take_again = (
        round(float(wta) / 100.0, 2)
        if wta is not None and float(wta) >= 0
        else None
    )
    return {
        "rating": round(float(node["avgRating"]), 2),
        "difficulty": round(float(node["avgDifficulty"]), 2),
        "would_take_again": would_take_again,
        "source": "RateMyProfessor",
    }


def _load_seed(seed_path=None):
    target = seed_path or DEFAULT_SEED_PATH
    if not os.path.exists(target):
        return {}
    with open(target, "r", encoding="utf-8") as fh:
        return json.load(fh)


def seed_cache(db_path=None, seed_path=None, exclude=()):
    """Pre-populate the SQLite `cache` table from `rmp_seed.json`."""
    excluded = {normalize_professor_name(name) for name in exclude}
    seed = _load_seed(seed_path)
    count = 0
    for name, entry in seed.items():
        key = normalize_professor_name(name)
        if key and key not in excluded:
            set_cached("ratemyprofessor", key, entry, db_path=db_path)
            count += 1
    return count


def get_rating(
    professor,
    db_path=None,
    ttl_seconds=DEFAULT_TTL_SECONDS,
    allow_live=True,
    allow_seed=True,
    seed_path=None,
):
    """Look up professor rating via SQLite cache -> live RMP fetch -> seed fallback."""
    key = normalize_professor_name(professor)
    if not key:
        return None

    cached = get_cached("ratemyprofessor", key, db_path=db_path, ttl_seconds=ttl_seconds)
    if cached is not None:
        return cached

    if allow_live:
        try:
            live = fetch_rmp_live(professor)
            if live is not None:
                set_cached("ratemyprofessor", key, live, db_path=db_path)
                return live
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError):
            pass

    if allow_seed:
        seed = _load_seed(seed_path)
        entry = seed.get(key)
        if entry is not None:
            set_cached("ratemyprofessor", key, entry, db_path=db_path)
            return entry

    return None
