"""SIS Course Copilot backend.

    POST /enrich        course page HTML -> sidebar HTML fragment
    GET  /recommend     recommended courses filling unmet requirements
    GET  /tips/<course> list crowd tips      (roadmap: in-memory stub)
    POST /tips/<course> add a crowd tip      (roadmap: in-memory stub)
    GET  /health        liveness check for the proxy

/enrich accepts either body format, so the C side can pick whichever is easier:
  * JSON:     {"course_code": "CS 112", "html": "<html>..."}
  * raw HTML: body is the page, course code in ?course=CS+112 (optional)

Any 2xx response body is the fragment to insert before </body>. Any non-2xx
means "relay the original page untouched".

Set HARDCODED=1 to make /enrich ignore its input and return a fixed sidebar
(build-order step 1: proving injection works).
"""
import os
import traceback

from flask import Flask, Response, jsonify, request

from blurb import make_blurb
from parse import normalize_code, parse_course
from sidebar import render_hardcoded, render_sidebar

# Person C's real implementations replace the stubs as soon as they exist.
try:
    from degree import degree_check, recommend
except ImportError:
    from stubs import degree_check
    recommend = None
try:
    from sources import get_rating
except ImportError:
    from stubs import get_rating

app = Flask(__name__)
MAX_HTML_BYTES = 5 * 1024 * 1024
TIPS = {"CS 112": ["Start the proxy project early — the TLS part takes longest."]}


def _fragment(html):
    return Response(html, content_type="text/html; charset=utf-8")


def _read_enrich_input():
    if request.is_json:
        body = request.get_json(silent=True) or {}
        return body.get("html") or "", body.get("course_code") or ""
    html = request.get_data(cache=False, as_text=True)
    return html, request.args.get("course", "")


@app.post("/enrich")
def enrich():
    if request.content_length and request.content_length > MAX_HTML_BYTES:
        return "page too large", 413
    if os.environ.get("HARDCODED") == "1":
        return _fragment(render_hardcoded())

    try:
        html, code_hint = _read_enrich_input()
        if not html.strip():
            return "empty html", 400

        course = parse_course(html, code_hint)

        fit = {}
        try:
            fit = degree_check(course["code"]) or {}
        except Exception:
            traceback.print_exc()

        rating = None
        try:
            rating = get_rating(course["instructor"])
        except Exception:
            traceback.print_exc()

        blurb = make_blurb(course, fit)
        tips = TIPS.get(course["code"], [])
        return _fragment(render_sidebar(course, fit, rating, blurb, tips))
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
    return jsonify(recommend(current_schedule=busy, rating_fn=get_rating, limit=limit))


@app.get("/health")
def health():
    return "ok"


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)))
