"""LLMProxy client wrapper for Tufts LLMProxy (with optional llmproxy package support)."""
import os
import requests
from dotenv import load_dotenv

_HERE = os.path.dirname(os.path.abspath(__file__))
# backend/.env first, then the repo-root .env (neither overrides real env vars).
load_dotenv(os.path.join(_HERE, ".env"))
load_dotenv(os.path.join(os.path.dirname(_HERE), ".env"))

DEFAULT_MODEL = os.environ.get("LLMPROXY_MODEL", "4o-mini")
DEFAULT_TIMEOUT = float(os.environ.get("LLMPROXY_TIMEOUT", "25"))
# Tufts LLMProxy endpoint; only the API key is secret.
DEFAULT_ENDPOINT = "https://a061igc186.execute-api.us-east-1.amazonaws.com/prod"


def _endpoint():
    url = (os.environ.get("LLMPROXY_ENDPOINT") or "").strip()
    if url and not url.startswith(("http://", "https://")):
        # Usually the API key pasted into the wrong variable; never echo it.
        print("[llm] LLMPROXY_ENDPOINT is not a URL; using the default Tufts endpoint")
        url = ""
    return url or DEFAULT_ENDPOINT


def is_configured():
    return bool(os.environ.get("LLMPROXY_API_KEY") and _endpoint())


def generate(
    query,
    system="You are a helpful assistant.",
    model=None,
    temperature=0.0,
    lastk=0,
    session_id="SISCopilot",
    rag_usage=False,
    timeout=None,
):
    """Call Tufts LLMProxy and return the text result, or raise on failure."""
    model = model or DEFAULT_MODEL
    timeout = timeout if timeout is not None else DEFAULT_TIMEOUT

    try:
        from llmproxy import LLMProxy  # type: ignore

        client = LLMProxy()
        resp = client.generate(
            model=model,
            system=system,
            query=query,
            temperature=temperature,
            lastk=lastk,
            session_id=session_id,
            rag_usage=rag_usage,
        )
        if isinstance(resp, dict):
            return (resp.get("result") or "").strip()
        return (str(resp) if resp is not None else "").strip()
    except ImportError:
        pass

    endpoint = _endpoint()
    api_key = (os.environ.get("LLMPROXY_API_KEY") or "").strip()
    if not endpoint or not api_key:
        raise RuntimeError("LLMPROXY_ENDPOINT and LLMPROXY_API_KEY must be set")

    payload = {
        "model": model,
        "system": system,
        "query": query,
        "temperature": temperature,
        "lastk": lastk,
        "session_id": session_id,
        "rag_usage": rag_usage,
    }
    resp = requests.post(
        endpoint,
        json=payload,
        headers={"x-api-key": api_key, "Content-Type": "application/json"},
        timeout=timeout,
    )
    resp.raise_for_status()
    data = resp.json()
    if isinstance(data, dict):
        return (data.get("result") or data.get("response") or "").strip()
    return str(data).strip()
