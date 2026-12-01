"""The single LLM call: course description + degree status -> 2-sentence blurb.

Provider, in order:
  1. Tufts LLMProxy when LLMPROXY_API_KEY is set (model "4o-mini" = GPT-4o-mini).
  2. OpenAI directly when OPENAI_API_KEY is set.
Without a key, or on any error/timeout, it falls back to a deterministic
template so the sidebar always renders.
"""
import json
import os
import urllib.request

LLMPROXY_ENDPOINT = os.environ.get(
    "LLMPROXY_ENDPOINT", "https://a061igc186.execute-api.us-east-1.amazonaws.com/prod")
LLMPROXY_MODEL = os.environ.get("LLMPROXY_MODEL", "4o-mini")

MODEL = os.environ.get("BLURB_MODEL", "gpt-4o-mini")
TIMEOUT_S = float(os.environ.get("BLURB_TIMEOUT", "20"))

_cache = {}  # course code -> blurb; one call per course per process


class Blurb(str):
    """The blurb text; .ai is True only if an LLM actually wrote it."""
    ai = False


def _mark(text, ai):
    b = Blurb(text)
    b.ai = ai
    return b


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


def _llmproxy(system, query):
    """Tufts LLMProxy generate() over plain HTTP (same request as their client)."""
    body = json.dumps({
        "model": LLMPROXY_MODEL, "system": system, "query": query,
        "temperature": 0.4, "lastk": 0, "session_id": "SISCopilot",
        "rag_usage": False, "options": {"websearch": False},
    }).encode()
    req = urllib.request.Request(LLMPROXY_ENDPOINT, data=body, method="POST", headers={
        "x-api-key": os.environ["LLMPROXY_API_KEY"],
        "request_type": "call",
        "Content-Type": "application/json",
    })
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        res = json.loads(resp.read().decode("utf-8"))
    text = (res.get("result") or res.get("response") or "").strip()
    if not text:
        raise RuntimeError(f"no result in response: {str(res)[:200]}")
    return text


def make_blurb(course, fit):
    key = course.get("code") or course.get("title")
    if key in _cache:
        return _cache[key]

    blurb = None
    system = ("You advise a Tufts student choosing courses. In exactly 2 short "
              "sentences, say why this course does or doesn't fit them. Be concrete; "
              "don't invent facts beyond what's given.")
    facts = (f"Course: {course.get('code')} {course.get('title')}\n"
             f"Description: {course.get('description') or '(none)'}\n"
             f"Degree check: {fit}\n")
    if os.environ.get("LLMPROXY_API_KEY"):
        try:
            blurb = _llmproxy(system, facts)
        except Exception as e:  # never let the LLM break the sidebar
            print(f"[blurb] LLMProxy failed, using fallback: {e}")
    elif os.environ.get("OPENAI_API_KEY"):
        try:
            from openai import OpenAI
            client = OpenAI(timeout=TIMEOUT_S, max_retries=0)
            prompt = system + "\n\n" + facts
            resp = client.chat.completions.create(
                model=MODEL,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=120,
                temperature=0.4,
            )
            blurb = (resp.choices[0].message.content or "").strip() or None
        except Exception as e:  # never let the LLM break the sidebar
            print(f"[blurb] LLM failed, using fallback: {e}")

    blurb = _mark(blurb, True) if blurb else _mark(_fallback(course, fit), False)
    if key:
        _cache[key] = blurb
    return blurb
