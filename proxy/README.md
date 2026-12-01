# Proxy (Component 1)

The CS112 MITM proxy, plus sidebar injection for SIS pages.

```sh
sudo apt install libssl-dev     # once
make
./proxy 9099 proxy_ca.crt proxy_ca.key
```

Point Firefox at HTTP/HTTPS proxy `localhost:9099` and trust `proxy_ca.crt` as a CA.

## What it does

For each request whose host matches `COPILOT_HOSTS` (and whose path contains one of
`COPILOT_PATHS`, if set), and only for GET and POST:

1. Strips `Accept-Encoding`, `If-None-Match`, and `If-Modified-Since` from the request,
   so the server sends back a fresh, uncompressed 200.
2. If the response is `200` + `text/html` and not compressed, it buffers the whole body
   (Content-Length, chunked, or close-delimited).
3. Sends `POST 127.0.0.1:5000/enrich?host=<host>&path=<path>` with `Content-Type: text/html`,
   and the page as the body (the raw-HTML format from `backend/README.md`).
4. On a `200` with a non-empty body, inserts the body just before the last `</body>`.
   It then sends the page with a fresh `Content-Length`, without `Transfer-Encoding` or
   `Content-Security-Policy`, and with `X-Copilot: injected`.
5. In every other case, the original page goes out unchanged (`X-Copilot: passthrough`).
   That covers the backend being down or timing out, a non-200 reply, an empty fragment,
   and a page with no `</body>`.

Everything else is relayed exactly as before.

| env var | default | |
|---|---|---|
| `COPILOT_HOSTS` | `tufts.edu` | comma list; matches the host or any subdomain of it |
| `COPILOT_PATHS` | *(any)* | comma list of path substrings, case-insensitive |
| `COPILOT_BACKEND_PORT` | `5000` | |
| `COPILOT_TIMEOUT` | `10` | seconds to wait for the backend (LLM call included) |

**TODO once we see real SIS URLs:** narrow `COPILOT_HOSTS`/`COPILOT_PATHS` to the class
search pages, so the rest of SIS doesn't wait on the backend.

## Testing without SIS

```sh
python3 test_origin.py 8081 &            # fake origin: CL / chunked / EOF / gzip / json pages
python3 stub_backend.py 5000 &           # or: cd ../backend && HARDCODED=1 python app.py
COPILOT_HOSTS=127.0.0.1 ./proxy 9099 proxy_ca.crt proxy_ca.key &
curl -x localhost:9099 -i http://127.0.0.1:8081/chunked | grep -i 'x-copilot\|sis-copilot'
```

Kill the backend and repeat: the page should come back unchanged with `X-Copilot: passthrough`.
