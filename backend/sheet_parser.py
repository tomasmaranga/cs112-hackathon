"""PDF degree-sheet / transcript parser using pypdf + Tufts LLMProxy."""
import io
import json
import re

from pypdf import PdfReader

from degree import normalize_course_code
from llm_client import generate as llm_generate, is_configured

_ROW_RE = re.compile(
    r"\b(FA\d{2}|SP\d{2}|SU\d{2})\s+"
    r"([A-Z]{2,6}[\s\-]?\d{1,4}(?:-\d{2})?)\s+"
    r"(\d+\.\d+)\s+"
    r"(AP|IP|PE|[A-F][+-]?|P|S)\s+"
    r"([^\n\r]+)",
    re.I,
)


def extract_pdf_text(file_bytes):
    """Extract plain text from a PDF byte buffer."""
    reader = PdfReader(io.BytesIO(file_bytes))
    pages = []
    for idx, page in enumerate(reader.pages, start=1):
        txt = (page.extract_text() or "").strip()
        if txt:
            pages.append(f"--- PAGE {idx} ---\n{txt}")
    return "\n\n".join(pages)


def _strip_json_fences(raw):
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _normalize_course_items(items):
    seen = set()
    out = []
    for item in items or []:
        if isinstance(item, str):
            code = normalize_course_code(item)
            entry = {"code": code, "title": "", "term": "", "grade": "", "credits": None}
        elif isinstance(item, dict):
            code = normalize_course_code(item.get("code") or "")
            entry = {
                "code": code,
                "title": (item.get("title") or "").strip(),
                "term": (item.get("term") or "").strip(),
                "grade": (item.get("grade") or "").strip(),
                "credits": item.get("credits"),
            }
        else:
            continue
        if not code or code in seen:
            continue
        seen.add(code)
        out.append(entry)
    return out


def _regex_fallback_parse(pdf_text):
    """Deterministic fallback parser for Tufts Degree Audit PDFs."""
    taken = []
    in_prog = []
    for m in _ROW_RE.finditer(pdf_text or ""):
        term, raw_code, credits_s, grade, title = m.groups()
        code = normalize_course_code(raw_code)
        if not code:
            continue
        entry = {
            "code": code,
            "title": title.strip(),
            "term": term.upper(),
            "grade": grade.upper(),
            "credits": float(credits_s),
        }
        if entry["grade"] == "IP":
            in_prog.append(entry)
        else:
            taken.append(entry)

    program = ""
    prog_m = re.search(r"PROGRAM CODE:\s*([A-Z0-9\-]+)", pdf_text or "")
    if prog_m:
        program = prog_m.group(1).strip()

    suggested = "comp_bscs_2028"
    if "COMP-BA" in program:
        suggested = "comp_ba_2028"

    return {
        "student": {"name": "Student", "program": program or "Tufts University"},
        "taken_courses": _normalize_course_items(taken),
        "in_progress_courses": _normalize_course_items(in_prog),
        "suggested_major_id": suggested,
        "parser_mode": "regex_fallback",
    }


def parse_degree_sheet(pdf_text):
    """Parse extracted degree-audit / transcript text into structured course lists."""
    if not (pdf_text or "").strip():
        raise ValueError("Uploaded PDF contained no readable text.")

    if is_configured():
        system = (
            "You extract structured academic records from university degree audits or transcripts. "
            "Return ONLY valid JSON with no markdown fences and no extra commentary. "
            "Never invent courses that do not appear in the text."
        )
        query = (
            "Parse the following degree audit / transcript text into JSON with this exact schema:\n"
            "{\n"
            '  "student": {"name": string, "program": string, "catalog_year": string},\n'
            '  "taken_courses": [{"code": "DEPT NUM", "title": string, "term": string, "grade": string, "credits": number}],\n'
            '  "in_progress_courses": [{"code": "DEPT NUM", "title": string, "term": string, "grade": "IP", "credits": number}],\n'
            '  "suggested_major_id": "comp_bscs_2028" | "comp_ba_2028" | "comp_math_bs"\n'
            "}\n\n"
            "Rules:\n"
            "- Put courses with grade IP (in progress) ONLY in in_progress_courses.\n"
            "- Put completed courses (letter grades, AP, P, PE, etc.) in taken_courses.\n"
            "- Normalize course codes like 'CS 0011-01' -> 'CS 11', 'MATH0032' -> 'MATH 32'.\n"
            "- Deduplicate courses that appear in multiple sections.\n"
            "- Do NOT include courses listed only under 'SELECT FROM:' as taken.\n\n"
            f"TEXT:\n{pdf_text[:24000]}"
        )
        try:
            raw = llm_generate(query=query, system=system, temperature=0.0, timeout=30)
            parsed = json.loads(_strip_json_fences(raw))
            taken = _normalize_course_items(parsed.get("taken_courses"))
            in_prog = _normalize_course_items(parsed.get("in_progress_courses"))
            # Ensure no overlap between taken and in_progress
            taken_codes = {c["code"] for c in taken}
            in_prog = [c for c in in_prog if c["code"] not in taken_codes]
            if taken or in_prog:
                return {
                    "student": parsed.get("student") or {"name": "Student"},
                    "taken_courses": taken,
                    "in_progress_courses": in_prog,
                    "suggested_major_id": parsed.get("suggested_major_id") or "comp_bscs_2028",
                    "parser_mode": "llm",
                }
        except Exception as e:
            print(f"[sheet_parser] LLM parse failed, falling back to regex: {e}")

    return _regex_fallback_parse(pdf_text)
