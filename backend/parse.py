"""Pull course facts out of an SIS course page.

We don't control SIS markup, so every field is found with a few fallback
heuristics and is allowed to come back empty. Once real pages are saved in
samples/, tighten the SELECTORS below to match them.
"""
import re

from bs4 import BeautifulSoup

# e.g. "CS 112", "COMP-0112", "MATH 42A"
COURSE_CODE_RE = re.compile(r"\b([A-Z]{2,4})[\s\-]?(\d{2,4}[A-Z]?)\b")

# e.g. "MoWe 10:30AM - 11:45AM", "TR 1:30-2:45pm", "Mon/Wed 9:00 AM–10:15 AM"
TIME_RE = re.compile(
    r"\b((?:Mo|Tu|We|Th|Fr|Sa|Su|Mon|Tue|Wed|Thu|Fri|[MTWRF]{1,5})"
    r"(?:[/,\s]*(?:Mo|Tu|We|Th|Fr|Sa|Su|Mon|Tue|Wed|Thu|Fri))*)\s+"
    r"(\d{1,2}:\d{2}\s*(?:[AaPp][Mm])?)\s*[-–]\s*(\d{1,2}:\d{2}\s*(?:[AaPp][Mm])?)"
)

# CSS selectors tried in order for each field. Put real SIS selectors first.
SELECTORS = {
    "title": ["[data-field=title]", ".course-title", "h1", "h2", "title"],
    "description": ["[data-field=description]", ".course-description",
                    "#description", ".description"],
    "instructor": ["[data-field=instructor]", ".instructor", ".instructors"],
}

LABELS = {
    "description": ("description", "course description"),
    "instructor": ("instructor", "instructors", "faculty"),
}


def _text(node):
    return " ".join(node.get_text(" ", strip=True).split()) if node else ""


def _first(soup, field):
    for sel in SELECTORS[field]:
        txt = _text(soup.select_one(sel))
        if txt:
            return txt
    return ""


def _by_label(soup, field):
    """Find '<dt>Instructor</dt><dd>X</dd>' / '<th>..</th><td>..</td>' / 'Instructor: X'."""
    for label in LABELS[field]:
        node = soup.find(string=re.compile(rf"^\s*{label}\s*:?\s*$", re.I))
        if node is None:
            continue
        el = node.parent
        sib = el.find_next_sibling()
        if sib is not None and _text(sib):
            return _text(sib)
        nxt = el.find_next(string=lambda s: s.strip())
        if nxt:
            return " ".join(nxt.split())
    # inline "Instructor: Jane Doe"
    for label in LABELS[field]:
        m = re.search(rf"\b{label}\s*:\s*([^\n|]+)", soup.get_text("\n"), re.I)
        if m:
            return m.group(1).strip()
    return ""


def normalize_code(raw):
    """'comp-0112' -> 'COMP 112'. Returns '' if it doesn't look like a code."""
    m = COURSE_CODE_RE.search((raw or "").upper())
    if not m:
        return ""
    dept, num = m.groups()
    digits = re.match(r"\d+", num).group()
    return f"{dept} {int(digits)}{num[len(digits):]}"


def parse_course(html, course_code=""):
    soup = BeautifulSoup(html or "", "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    title = _first(soup, "title")
    description = _first(soup, "description") or _by_label(soup, "description")
    instructor = _first(soup, "instructor") or _by_label(soup, "instructor")

    code = normalize_code(course_code) or normalize_code(title) \
        or normalize_code(soup.get_text(" ")[:2000])

    # Drop the code from the title if it's prefixed: "CS 112 - Networks" -> "Networks"
    if code and title:
        stripped = re.sub(r"^\s*[A-Z]{2,4}[\s\-]?\d{2,4}[A-Z]?\s*[-–:|]\s*", "", title)
        title = stripped or title

    body_text = soup.get_text(" ")
    times = []
    for days, start, end in TIME_RE.findall(body_text):
        slot = f"{days} {start.strip()}–{end.strip()}"
        if slot not in times:
            times.append(slot)

    return {
        "code": code,
        "title": title,
        "description": description[:1500],
        "instructor": instructor,
        "meeting_times": times[:4],
    }
