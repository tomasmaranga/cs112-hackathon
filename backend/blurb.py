"""The single LLM call: course description + degree status -> 2-sentence blurb.

Uses Tufts LLMProxy when LLMPROXY_API_KEY and LLMPROXY_ENDPOINT are set.
Without credentials, or on any error/timeout, it falls back to a deterministic
template so the sidebar always renders.
"""
import os

from llm_client import generate as llm_generate, is_configured

MODEL = os.environ.get("BLURB_MODEL", "4o-mini")
TIMEOUT_S = float(os.environ.get("BLURB_TIMEOUT", "6"))

_cache = {}  # (course code, counts_toward) -> blurb


def _fallback(course, fit):
    name = course.get("code") or "This course"
    if fit.get("already_taken"):
        return f"You've already taken {name}, so it won't add new credit."
    if fit.get("counts_toward"):
        s = f"{name} counts toward your {fit['counts_toward']} requirement"
        if fit.get("left") is not None:
            s += f" ({fit['left']} of {fit.get('needed', '?')} still open)"
        s += "."
    else:
        s = f"{name} doesn't fill one of your remaining requirements."
    if fit.get("prereqs_met") is False:
        s += " You're missing prerequisites: " + ", ".join(fit.get("missing_prereqs") or []) + "."
    return s


def make_blurb(course, fit):
    code = course.get("code") or course.get("title")
    key = (code, fit.get("counts_toward"), fit.get("already_taken"), fit.get("prereqs_met"))
    if key in _cache:
        return _cache[key]

    blurb = None
    if is_configured():
        try:
            system = (
                "You advise a Tufts student choosing courses. In exactly 2 short "
                "sentences, say why this course does or doesn't fit them. Be concrete; "
                "don't invent facts beyond what's given."
            )
            prompt = (
                f"Course: {course.get('code')} {course.get('title')}\n"
                f"Description: {course.get('description') or '(none)'}\n"
                f"Degree check: {fit}\n"
            )
            blurb = llm_generate(
                query=prompt,
                system=system,
                model=MODEL,
                temperature=0.4,
                timeout=TIMEOUT_S,
            ) or None
        except Exception as e:  # never let the LLM break the sidebar
            print(f"[blurb] LLM failed, using fallback: {e}")

    blurb = blurb or _fallback(course, fit)
    if code:
        _cache[key] = blurb
    return blurb
