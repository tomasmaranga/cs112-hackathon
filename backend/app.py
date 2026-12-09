"""SIS Course Copilot backend.

    GET  /              degree sheet upload & session management UI
    GET  /upload        degree sheet upload & session management UI
    GET  /api/majors    list available major requirement templates
    GET  /api/session   check if a previous session cookie is active
    DELETE /api/session clear the active session
    POST /api/session/parse   parse uploaded PDF -> preview JSON for confirmation
    POST /api/session/confirm save confirmed courses + major to SQLite & set cookie
    GET  /api/session/summary per-requirement progress for active session
    POST /enrich        course page HTML -> sidebar HTML fragment
    GET  /recommend     recommended courses filling unmet requirements
    GET  /tips/<course> list crowd tips      (roadmap: in-memory stub)
    POST /tips/<course> add a crowd tip      (roadmap: in-memory stub)
    GET  /health        liveness check for the proxy
"""
import base64
import os
import traceback

from flask import Flask, Response, jsonify, make_response, request

from blurb import make_blurb
from majors_catalog import list_majors, load_major
from parse import normalize_code, parse_course
from sessions import (
    SESSION_COOKIE_NAME,
    build_degree_sheet_for_session,
    delete_session,
    get_latest_session,
    get_session,
    save_session,
)
from sheet_parser import extract_pdf_text, parse_degree_sheet
from sidebar import render_hardcoded, render_setup_sidebar, render_sidebar
from upload_ui import UPLOAD_HTML

# Person C's real implementations replace the stubs as soon as they exist.
try:
    from degree import degree_check, recommend, summarize_requirements
except ImportError:
    from stubs import degree_check
    recommend = None
    summarize_requirements = None
try:
    from sources import get_rating
except ImportError:
    from stubs import get_rating

app = Flask(__name__)
MAX_HTML_BYTES = 5 * 1024 * 1024
MAX_PDF_BYTES = 10 * 1024 * 1024
TIPS = {"CS 112": ["Start the proxy project early — the TLS part takes longest."]}


@app.after_request
def _add_cors(resp):
    origin = request.headers.get("Origin")
    if origin:
        resp.headers["Access-Control-Allow-Origin"] = origin
        resp.headers["Access-Control-Allow-Credentials"] = "true"
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
        resp.headers["Vary"] = "Origin"
    return resp


def _fragment(html):
    return Response(html, content_type="text/html; charset=utf-8")


def _active_session():
    sid = request.cookies.get(SESSION_COOKIE_NAME) or request.args.get("session_id")
    return get_session(sid) if sid else None


def _active_sheet():
    sess = _active_session() or get_latest_session()
    return build_degree_sheet_for_session(sess) if sess else None


def _active_or_latest_session():
    req_sid = request.args.get("session_id")
    if req_sid is not None:
        if not req_sid or req_sid == "none":
            return None
        return get_session(req_sid)
    return _active_session() or get_latest_session()


def _read_enrich_input():
    if request.is_json:
        body = request.get_json(silent=True) or {}
        return body.get("html") or "", body.get("course_code") or ""
    html = request.get_data(cache=False, as_text=True)
    return html, request.args.get("course", "")


@app.get("/")
@app.get("/upload")
def upload_page():
    return _fragment(UPLOAD_HTML)


@app.get("/api/majors")
def api_majors():
    return jsonify(list_majors())


@app.get("/api/session")
def api_get_session():
    sess = _active_session()
    if not sess:
        return jsonify({"active": False})
    return jsonify({"active": True, "session": sess})


@app.delete("/api/session")
def api_delete_session():
    sid = request.cookies.get(SESSION_COOKIE_NAME)
    if sid:
        delete_session(sid)
    else:
        latest = get_latest_session()
        if latest:
            delete_session(latest["session_id"])
    resp = make_response(jsonify({"ok": True}))
    resp.delete_cookie(SESSION_COOKIE_NAME)
    return resp


@app.post("/api/session/parse")
def api_parse_sheet():
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify(error="Please upload a PDF file."), 400
    raw = f.read(MAX_PDF_BYTES + 1)
    if len(raw) > MAX_PDF_BYTES:
        return jsonify(error="PDF exceeds 10 MB limit."), 413
    try:
        text = extract_pdf_text(raw)
        parsed = parse_degree_sheet(text)
    except Exception as exc:
        traceback.print_exc()
        return jsonify(error=f"Failed to parse PDF: {exc}"), 400

    major_id = (request.form.get("major_id") or "").strip() or parsed.get("suggested_major_id") or "comp_bscs_2028"
    if not load_major(major_id):
        major_id = "comp_bscs_2028"
    parsed["major_id"] = major_id
    return jsonify(parsed)


@app.post("/api/session/confirm")
def api_confirm_session():
    body = request.get_json(silent=True) or {}
    taken = body.get("taken_courses")
    if taken is None:
        return jsonify(error="taken_courses is required"), 400

    major_id = (body.get("major_id") or "comp_bscs_2028").strip()
    if not load_major(major_id):
        return jsonify(error=f"Unknown major_id: {major_id}"), 400

    existing_sid = request.cookies.get(SESSION_COOKIE_NAME)
    sess = save_session(
        taken_courses=taken,
        in_progress_courses=body.get("in_progress_courses") or [],
        student=body.get("student") or {"name": "Student"},
        major_id=major_id,
        session_id=existing_sid,
    )
    resp = make_response(jsonify({"ok": True, "session": sess}))
    resp.set_cookie(
        SESSION_COOKIE_NAME,
        sess["session_id"],
        max_age=30 * 24 * 3600,
        httponly=True,
        samesite="Lax",
    )
    return resp


@app.get("/api/session/summary")
def api_session_summary():
    sess = _active_session()
    if not sess:
        return jsonify(error="No active session"), 404
    sheet = build_degree_sheet_for_session(sess)
    major = load_major(sess.get("major_id")) or {}
    reqs = summarize_requirements(sheet) if summarize_requirements else []
    return jsonify({
        "student": sess.get("student"),
        "major_id": sess.get("major_id"),
        "major_name": major.get("name") or sess.get("major_id"),
        "taken_count": len(sess.get("taken_courses") or []),
        "in_progress_count": len(sess.get("in_progress_courses") or []),
        "requirements": reqs,
    })


@app.post("/enrich")
def enrich():
    if request.content_length and request.content_length > MAX_HTML_BYTES:
        return "page too large", 413
    if os.environ.get("HARDCODED") == "1":
        return _fragment(render_hardcoded())

    try:
        action = (request.args.get("action") or "").strip().lower()
        if action == "reset":
            sess = _active_or_latest_session()
            if sess:
                delete_session(sess["session_id"])
            return _fragment(render_setup_sidebar(list_majors(), reset=True))

        if action == "parse":
            body = request.get_json(force=True, silent=True) or {}
            b64 = body.get("pdf_base64") or ""
            if "," in b64:
                b64 = b64.split(",", 1)[1]
            raw_pdf = base64.b64decode(b64)
            if len(raw_pdf) > MAX_PDF_BYTES:
                return jsonify(error="PDF exceeds 10 MB limit."), 413
            text = extract_pdf_text(raw_pdf)
            parsed = parse_degree_sheet(text)
            major_id = (body.get("major_id") or "").strip() or parsed.get("suggested_major_id") or "comp_bscs_2028"
            if not load_major(major_id):
                major_id = "comp_bscs_2028"
            parsed["major_id"] = major_id
            return jsonify(parsed)

        if action == "confirm":
            body = request.get_json(force=True, silent=True) or {}
            major_id = (body.get("major_id") or "comp_bscs_2028").strip()
            if not load_major(major_id):
                major_id = "comp_bscs_2028"
            existing_sid = request.cookies.get(SESSION_COOKIE_NAME)
            sess = save_session(
                taken_courses=body.get("taken_courses") or [],
                in_progress_courses=body.get("in_progress_courses") or [],
                student=body.get("student") or {"name": "Student"},
                major_id=major_id,
                session_id=existing_sid,
            )
            html = body.get("course_html") or ""
            code_hint = body.get("course_code") or ""
            if not html.strip():
                return _fragment(render_setup_sidebar(list_majors()))
        else:
            html, code_hint = _read_enrich_input()
            if not html.strip():
                return "empty html", 400
            sess = _active_or_latest_session()
            if not sess:
                return _fragment(render_setup_sidebar(list_majors()))

        course = parse_course(html, code_hint)
        sheet = build_degree_sheet_for_session(sess)

        fit = {}
        try:
            fit = degree_check(course["code"], sheet=sheet) or {}
        except Exception:
            traceback.print_exc()

        rating = None
        try:
            rating = get_rating(course["instructor"])
        except Exception:
            traceback.print_exc()

        blurb = make_blurb(course, fit)
        tips = TIPS.get(course["code"], [])
        student_name = (sess.get("student") or {}).get("name")
        return _fragment(render_sidebar(course, fit, rating, blurb, tips, student_name=student_name, session_id=sess.get("session_id")))
    except Exception:
        traceback.print_exc()
        return "enrich failed", 500


@app.get("/tips/<path:course>")
def get_tips(course):
    return jsonify(TIPS.get(normalize_code(course), []))


@app.post("/tips/<path:course>")
def add_tip(course):
    code = normalize_code(course)
    tip = ((request.get_json(silent=True) or {}).get("tip") or "").strip()
    if not code or not tip:
        return jsonify(error="need a course code and {\"tip\": \"...\"}"), 400
    TIPS.setdefault(code, []).append(tip[:500])
    return jsonify(TIPS[code]), 201


@app.get("/recommend")
def get_recommendations():
    if recommend is None:
        return jsonify(error="recommender not available"), 501
    busy = request.args.getlist("busy")
    try:
        limit = max(1, min(20, int(request.args.get("limit", 5))))
    except ValueError:
        return jsonify(error="limit must be an integer"), 400
    sheet = _active_sheet()
    return jsonify(recommend(current_schedule=busy, sheet=sheet, rating_fn=get_rating, limit=limit))


@app.get("/health")
def health():
    return "ok"


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "5000")))
