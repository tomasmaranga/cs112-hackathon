"""LLMProxy client wrapper for Tufts LLMProxy (with optional llmproxy package support)."""
import os
import requests
from dotenv import load_dotenv

_HERE = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(_HERE, ".env"))

DEFAULT_MODEL = os.environ.get("LLMPROXY_MODEL", "4o-mini")
DEFAULT_TIMEOUT = float(os.environ.get("LLMPROXY_TIMEOUT", "25"))


def is_configured():
    return bool(os.environ.get("LLMPROXY_API_KEY") and os.environ.get("LLMPROXY_ENDPOINT"))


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

    endpoint = (os.environ.get("LLMPROXY_ENDPOINT") or "").strip()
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
