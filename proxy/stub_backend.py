"""Stand-in for the real backend so the proxy can be tested on its own.

Implements the same contract the real backend must follow:

    POST /enrich?host=<host>&path=<url-encoded path>
    body: the page's raw HTML (Content-Type: text/html)

    -> 200 + HTML fragment   the proxy inserts it right before </body>
    -> 200 empty / 204 / any error / timeout
                             the proxy relays the original page untouched

Stdlib only:  python3 stub_backend.py [port]
"""
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

SIDEBAR = """<div id="sis-copilot" style="position:fixed;top:80px;right:16px;width:280px;
z-index:2147483647;background:#fff;border:2px solid #3172ae;border-radius:8px;
padding:12px 14px;font:14px/1.4 sans-serif;color:#222;box-shadow:0 4px 16px rgba(0,0,0,.2)">
<div style="font-weight:bold;color:#3172ae;margin-bottom:6px">SIS Course Copilot</div>
<div>Injected by the proxy for <code style="font-size:12px">{path}</code></div>
<div style="margin-top:8px;font-size:11px;color:#777">stub backend: unofficial, confirm with your advisor</div>
</div>"""


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        url = urlparse(self.path)
        if url.path != "/enrich":
            self.send_error(404)
            return
        qs = parse_qs(url.query)
        page = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        path = qs.get("path", ["?"])[0]
        print(f"enrich host={qs.get('host', ['?'])[0]} path={path} html={len(page)} bytes",
              flush=True)
        safe = path.replace("&", "&amp;").replace("<", "&lt;")
        body = SIDEBAR.format(path=safe).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
    print(f"stub backend on 127.0.0.1:{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
