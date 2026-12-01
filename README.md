# SIS Course Copilot

An HTTPS proxy that turns Tufts SIS course listings into a personalized advising
layer. It aggregates outside data (RateMyProfessor, Coursicle), checks each course
against *your* degree requirements, and injects a sidebar directly into the SIS page.

Built on top of our CS112 final-project MITM proxy (C).

## Why a proxy, not a browser plugin?

- **No install, every device.** The proxy rewrites pages before any browser renders
  them, including mobile Safari where extensions barely exist — which is exactly
  where people register for classes.
- **Shared infrastructure, invisible to the user.** One proxy fetches each professor
  and course once, caches it server-side, and serves the whole campus. Per-student
  scraping would get rate-limited and blocked.
- **The degree sheet is the proxy's memory.** Your parsed degree progress lives
  server-side, so it works the same on laptop and phone with nothing to re-upload.
- **Sees and acts on all traffic at the network layer** — block, rewrite, inject —
  before the browser gets the content.

## Architecture

```
Browser ──TLS──► C Proxy (Part 1) ──TLS──► SIS / RMP / Coursicle
                     │
                     │ for SIS course pages only
                     ▼
              Python backend (localhost:5000) ── LLM API
                     │
                     ▼
              SQLite (cache + crowd tips + degree sheets)
```

The C proxy already does MITM, decryption, and header injection. We add: detect SIS
course pages, hand their HTML to a Python backend, inject the backend's sidebar into
the response.

## Components

### 1. C proxy changes (existing code)

SIS class search is a JavaScript app: the page loads empty and results arrive as JSON
(`siscs.it.tufts.edu/.../IScript_getSearchresultsAll3`), so there is no per-course HTML
for the proxy to rewrite. What the proxy does instead (details in `proxy/README.md`):

1. **Inject:** on `sis.it.tufts.edu` pages whose URL contains `tab=TFP_CLASS_SEARCH`, it
   strips `Accept-Encoding`, buffers the page (Content-Length, chunked, or close-delimited),
   inserts `<script src="/__copilot/copilot.js">` before `</body>`, recomputes
   `Content-Length`, and drops `Transfer-Encoding`.
2. **Button:** `copilot.js` adds a **Copilot** button to every course row as SIS draws it.
3. **Answer locally:** clicking it POSTs that course's facts to `/__copilot/enrich` on the
   SIS origin. The proxy answers `/__copilot/*` itself and never sends it to SIS. It calls
   backend `/enrich` and returns the sidebar, so there are no CORS problems and the
   backend stays on localhost.

**Scope guard:** only that page is touched. On any failure (backend down, no `</body>`,
compressed body), the original page is relayed untouched and the button says Copilot is
unavailable. Never break browsing.

### 2. Python backend (`localhost:5000`)

`POST /enrich` — input: course HTML + course code.
1. Parse code, title, description, meeting times (BeautifulSoup).
2. Look up each data source, cache-first (see Component 3).
3. Run the degree check (Component 4).
4. One LLM call: description + remaining requirements -> a 2-sentence
   "why this fits you" blurb.
5. Render and return a sidebar HTML fragment.

`GET/POST /tips/<course>` — read/write crowd tips. *(roadmap; stub for demo)*

### 3. Data sources + cache (SQLite)

Table `cache(source, key, json, fetched_at)`. Check cache first; fetch and store on
miss or stale entry.

- **RateMyProfessor:** professor -> rating, difficulty, would-take-again.
- **Coursicle:** course -> seats, fill history. *(roadmap if short on time)*

Fetching happens in the backend, once per professor/course, shared across all users.
For the live demo, one real RMP fetch + cached JSON for the rest is enough.

### 4. Degree engine (the differentiator)

**Ingest:** parse CS + Math degree sheets once into
`requirements(category, needed, satisfied_by[])` and `taken_courses[]`.
For the demo, hand-encode a real sheet as JSON — do not build a general PDF parser
today.

**Check, per course:**
- Satisfies a still-unmet requirement? -> "Counts toward: Math elective (1 of 2 left)"
- Prereqs met? -> compare against `taken_courses`.
- Already taken? -> flag it.

**Bonus:** `GET /recommend` returns courses filling remaining requirements, ranked by
rating with no schedule conflict. Strong slide bullet even if mocked.

### 5. Sidebar UI

A single injected `<div>` fixed to the right of the page: course title, reputation
card (rating/difficulty with source labels), degree-fit badge, LLM blurb, crowd tips.
Inline styles so it survives injection. Every external number gets a source label and
an "unofficial — confirm with advisor" note.

## Build order (ranked by demo value)

1. **Injection works** — proxy puts any hardcoded sidebar on a real SIS course page.
2. **Degree check live** — real result from the parsed sheet.
3. **One real external source** (RMP) through the cache.
4. **LLM blurb.**
5. Everything else = roadmap.

Finishing only 1 and 2 still gives a compelling screenshot and a real story.

## Testing

- `curl` a saved SIS course HTML straight to the backend to debug enrichment without
  the proxy in the loop.
- End-to-end: Firefox -> proxy -> modified SIS page.
- Fallback: kill the backend, confirm SIS still loads normally.

## Trust / honesty design

- Label every external number with its source; mark it "unofficial — confirm with
  your advisor." RMP is self-selected; degree rules change.
- The tool advises; it never auto-registers. The student decides.

## Roadmap

- Coursicle seat/fill trends
- Crowd-sourced tips shared across users
- Schedule-conflict detection against the SIS cart
- "What should I take next semester?" recommendation endpoint
- General degree-sheet PDF ingestion

## Ethics / limitations

SIS, RateMyProfessor, and Coursicle have terms of service on scraping, and degree
sheets are personal data. Fine for a one-day hackathon demo; a real deployment needs
consent, rate-limit friendliness, and official degree-audit integration.

## AI use disclosure

- Claude — backend scaffolding, this spec/README.
- GPT-4o-mini — course-fit blurbs at runtime.
