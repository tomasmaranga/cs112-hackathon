"""Pure Python degree-audit engine and course recommender (no Flask dependency)."""
import json
import os
import re

DEFAULT_SHEET_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "degree_sheet.json")

_COURSE_CODE_RE = re.compile(r"\b([A-Z]{2,6})[\s\-]?(\d{1,4}[A-Z]?)\b")
_MEETING_RE = re.compile(
    r"([A-Za-z/,\s]+?)\s+(\d{1,2}:\d{2}\s*(?:[AaPp][Mm])?)\s*[-–]\s*(\d{1,2}:\d{2}\s*(?:[AaPp][Mm])?)"
)
_DAY_TOKENS_RE = re.compile(r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun|Mo|Tu|We|Th|Fr|Sa|Su|[MTWRF])", re.I)

_DEPT_ALIASES = {
    "COMP": "CS",
}

_DAY_MAP = {
    "MO": "M", "MON": "M", "M": "M",
    "TU": "T", "TUE": "T", "T": "T",
    "WE": "W", "WED": "W", "W": "W",
    "TH": "R", "THU": "R", "R": "R",
    "FR": "F", "FRI": "F", "F": "F",
    "SA": "S", "SAT": "S",
    "SU": "U", "SUN": "U",
}

_sheet_cache = {}


def normalize_course_code(raw):
    """Normalize codes like 'comp-0112' or 'cs112' into 'CS 112'."""
    m = _COURSE_CODE_RE.search((raw or "").upper())
    if not m:
        return ""
    dept, num = m.groups()
    dept = _DEPT_ALIASES.get(dept, dept)
    digits = re.match(r"\d+", num).group()
    return f"{dept} {int(digits)}{num[len(digits):]}"


def _split_code(code):
    norm = normalize_course_code(code)
    if not norm:
        return "", None
    dept, rest = norm.split(" ", 1)
    digits = re.match(r"\d+", rest)
    return dept, (int(digits.group()) if digits else None)


def load_degree_sheet(path=None):
    """Load the degree sheet JSON from disk (cached by path and mtime)."""
    target = path or os.environ.get("DEGREE_SHEET_PATH") or DEFAULT_SHEET_PATH
    mtime = os.path.getmtime(target)
    cached = _sheet_cache.get(target)
    if cached and cached[0] == mtime:
        return cached[1]
    with open(target, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    _sheet_cache[target] = (mtime, data)
    return data


def _matches_requirement(code, req):
    explicit = {normalize_course_code(c) for c in req.get("courses") or []}
    if code in explicit:
        return True
    rule = req.get("rule")
    if not rule:
        return False
    excluded = {normalize_course_code(c) for c in rule.get("exclude") or []}
    if code in excluded:
        return False
    dept, num = _split_code(code)
    if not dept or num is None:
        return False
    if rule.get("dept") and dept != rule["dept"].upper():
        return False
    if rule.get("min_number") is not None and num < int(rule["min_number"]):
        return False
    if rule.get("max_number") is not None and num > int(rule["max_number"]):
        return False
    return True


def _check_prereqs(code, prereqs_map, taken_set):
    reqs = prereqs_map.get(code)
    if not reqs:
        return True, []
    missing = []
    for item in reqs:
        if isinstance(item, (list, tuple)):
            options = [normalize_course_code(opt) for opt in item if normalize_course_code(opt)]
            if options and not any(opt in taken_set for opt in options):
                missing.append(" or ".join(options))
        else:
            req_code = normalize_course_code(item)
            if req_code and req_code not in taken_set:
                missing.append(req_code)
    return len(missing) == 0, missing


def degree_check(course_code, sheet=None):
    """Check how `course_code` fits the student's degree sheet and prereqs."""
    sheet = sheet if sheet is not None else load_degree_sheet()
    code = normalize_course_code(course_code)
    taken_list = [normalize_course_code(c) for c in sheet.get("taken_courses") or []]
    taken_set = {c for c in taken_list if c}

    if not code:
        return {
            "counts_toward": None,
            "left": None,
            "needed": None,
            "prereqs_met": True,
            "missing_prereqs": [],
            "already_taken": False,
        }

    already_taken = code in taken_set
    prereqs_map = {
        normalize_course_code(k): v
        for k, v in (sheet.get("prereqs") or {}).items()
        if normalize_course_code(k)
    }
    prereqs_met, missing_prereqs = _check_prereqs(code, prereqs_map, taken_set)

    matching_open = None
    matching_any = None
    for req in sheet.get("requirements") or []:
        if not _matches_requirement(code, req):
            continue
        needed = int(req.get("needed", 0))
        satisfied_count = sum(1 for c in taken_set if _matches_requirement(c, req))
        left = max(0, needed - satisfied_count)
        entry = (req["category"], left, needed)
        if matching_any is None:
            matching_any = entry
        if left > 0 and matching_open is None:
            matching_open = entry
            break

    chosen = matching_open if matching_open is not None else (matching_any if already_taken else None)
    if chosen is not None:
        counts_toward, left, needed = chosen
    else:
        counts_toward, left, needed = None, None, None

    return {
        "counts_toward": counts_toward,
        "left": left,
        "needed": needed,
        "prereqs_met": prereqs_met,
        "missing_prereqs": missing_prereqs,
        "already_taken": already_taken,
    }


def _to_minutes(time_str):
    m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*([AaPp][Mm])?\s*$", time_str)
    if not m:
        return None
    hour = int(m.group(1))
    minute = int(m.group(2))
    ampm = (m.group(3) or "").upper()
    if ampm == "PM" and hour != 12:
        hour += 12
    elif ampm == "AM" and hour == 12:
        hour = 0
    return hour * 60 + minute


def parse_meeting_slots(meeting_times):
    """Parse meeting time strings into `(day_set, start_min, end_min)` tuples."""
    slots = []
    for raw in meeting_times or []:
        m = _MEETING_RE.search(raw)
        if not m:
            continue
        days_raw, start_raw, end_raw = m.groups()
        days = {_DAY_MAP[tok.upper()] for tok in _DAY_TOKENS_RE.findall(days_raw) if tok.upper() in _DAY_MAP}
        start_m = _to_minutes(start_raw)
        end_m = _to_minutes(end_raw)
        if days and start_m is not None and end_m is not None:
            slots.append((days, start_m, end_m))
    return slots


def schedules_conflict(times_a, times_b):
    """Return True if any meeting slot in `times_a` overlaps any slot in `times_b`."""
    slots_a = parse_meeting_slots(times_a)
    slots_b = parse_meeting_slots(times_b)
    for days_a, start_a, end_a in slots_a:
        for days_b, start_b, end_b in slots_b:
            if (days_a & days_b) and start_a < end_b and start_b < end_a:
                return True
    return False


def recommend(current_schedule=None, sheet=None, rating_fn=None, limit=5):
    """Recommend untaken courses filling remaining requirements with no time conflict."""
    sheet = sheet if sheet is not None else load_degree_sheet()
    current_schedule = list(current_schedule or [])
    catalog = sheet.get("courses") or {}

    candidates = []
    for raw_code, meta in catalog.items():
        code = normalize_course_code(raw_code)
        if not code:
            continue
        fit = degree_check(code, sheet=sheet)
        if fit["already_taken"] or not fit["counts_toward"] or not fit["left"]:
            continue
        meeting_times = meta.get("meeting_times") or []
        if current_schedule and schedules_conflict(meeting_times, current_schedule):
            continue

        instructor = meta.get("instructor") or ""
        rating_info = rating_fn(instructor) if (rating_fn and instructor) else None
        rating_val = rating_info.get("rating") if rating_info else None
        difficulty_val = rating_info.get("difficulty") if rating_info else None

        candidates.append({
            "code": code,
            "title": meta.get("title") or "",
            "instructor": instructor,
            "meeting_times": meeting_times,
            "degree_fit": fit,
            "rating": rating_info,
            "_sort_key": (
                0 if fit["prereqs_met"] else 1,
                -(rating_val if rating_val is not None else -1.0),
                difficulty_val if difficulty_val is not None else 99.0,
                code,
            ),
        })

    candidates.sort(key=lambda item: item["_sort_key"])
    for item in candidates:
        item.pop("_sort_key", None)
    return candidates[:max(0, int(limit))]


def summarize_requirements(sheet=None):
    """Return per-category progress [{category, needed, satisfied_count, left}]."""
    sheet = sheet if sheet is not None else load_degree_sheet()
    taken_set = {normalize_course_code(c) for c in sheet.get("taken_courses") or [] if normalize_course_code(c)}
    summary = []
    for req in sheet.get("requirements") or []:
        needed = int(req.get("needed", 0))
        satisfied = sum(1 for c in taken_set if _matches_requirement(c, req))
        summary.append({
            "category": req.get("category") or "Requirement",
            "needed": needed,
            "satisfied_count": satisfied,
            "left": max(0, needed - satisfied),
        })
    return summary
