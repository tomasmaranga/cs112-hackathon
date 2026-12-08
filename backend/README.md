# Backend (Components 2 + 5)

```sh
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python app.py                 # localhost:5000
HARDCODED=1 .venv/bin/python app.py     # fixed sidebar, ignores input (for proxy testing)
LLMPROXY_API_KEY=... .venv/bin/python app.py   # real blurbs via Tufts LLMProxy (4o-mini)
OPENAI_API_KEY=sk-... .venv/bin/python app.py   # or OpenAI directly; template fallback otherwise
```

## Contract for the proxy (Person A)

`POST /enrich`. Send the body in either format:

- raw page: `Content-Type: text/html`, body = page HTML, optional `?course=CS+112`
- JSON: `{"course_code": "CS 112", "html": "<html>..."}`

A `200` response means the body is the fragment to insert before `</body>`.
**Any other status means relay the original page untouched.** `GET /health` returns `ok`.

```sh
curl -X POST -H 'Content-Type: text/html' --data-binary @samples/fake_course.html \
  'localhost:5000/enrich?course=CS+112'
```

## Plugging in Person C's code

Add `degree.py` with `degree_check(code)` and `sources.py` with `get_rating(professor)`.
`app.py` imports them automatically instead of `stubs.py`. If either one throws,
the sidebar still renders without that section.

## Files

| file | what |
|---|---|
| `app.py` | Flask routes |
| `parse.py` | BeautifulSoup extraction. **Tune `SELECTORS` once real SIS pages are saved in `samples/`** |
| `sidebar.py` | inline-styled, auto-escaped sidebar template |
| `blurb.py` | one GPT-4o-mini call per course, cached, with template fallback |
| `stubs.py` | placeholder `degree_check` / `get_rating` |
