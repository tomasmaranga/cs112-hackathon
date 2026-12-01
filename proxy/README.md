# Proxy (Component 1)

The CS112 MITM proxy, plus sidebar injection for SIS pages.

```sh
sudo apt install libssl-dev     # once
make
./proxy 9099 proxy_ca.crt proxy_ca.key
```

Point Firefox at HTTP/HTTPS proxy `localhost:9099` and trust `proxy_ca.crt` as a CA.

## What it does

SIS class search is a JavaScript app: results arrive as JSON and are drawn in the
browser, so there is no per-course HTML to rewrite. Instead:

1. On `sis.it.tufts.edu` pages whose URL contains `tab=TFP_CLASS_SEARCH`, the proxy
   strips `Accept-Encoding`, buffers the page, and inserts
   `<script src="/__copilot/copilot.js"></script>` before `</body>` (`X-Copilot: injected`).
2. `copilot.js` adds a **Copilot** button to each course row (`.tfp_accordion_row`).
3. Clicking it POSTs that course's facts to `/__copilot/enrich?course=CS+15` on the SIS
   origin. The proxy answers `/__copilot/*` itself and never sends it to SIS: it forwards
   the request to backend `/enrich` and returns the sidebar fragment.
4. If the backend is down, SIS loads normally and the button says Copilot is unavailable.

`copilot.js` is read from disk on every request, so you can edit it without rebuilding.

| env var | default | |
|---|---|---|
| `COPILOT_HOSTS` | `sis.it.tufts.edu` | comma list; matches the host or any subdomain of it |
| `COPILOT_PATHS` | `tab=TFP_CLASS_SEARCH` | comma list of URL substrings, case-insensitive |
| `COPILOT_JS` | `copilot.js` | path to the injected script (run the proxy from `proxy/`) |
| `COPILOT_BACKEND_PORT` | `5000` | |
| `COPILOT_TIMEOUT` | `30` | seconds to wait for the backend (LLM call included) |

## Testing without SIS

```sh
SIS_PAGE=../backend/samples/results_rendered.html python3 test_origin.py 8081 &  # serves a saved SIS page at /psp/...
python3 stub_backend.py 5000 &           # or: cd ../backend && HARDCODED=1 python app.py
COPILOT_HOSTS=127.0.0.1 ./proxy 9099 proxy_ca.crt proxy_ca.key &
curl -x localhost:9099 -s 'http://127.0.0.1:8081/psp/x/?tab=TFP_CLASS_SEARCH' | tail -c 80
curl -x localhost:9099 -d '<h1>CS 15</h1>' 'http://127.0.0.1:8081/__copilot/enrich?course=CS+15'
```

Kill the backend: the page still loads, and `/__copilot/enrich` returns 502.
