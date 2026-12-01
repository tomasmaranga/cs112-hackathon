"""Fake "SIS" origin server for testing the proxy over plain HTTP.

    python3 test_origin.py [port]

Routes:
  /course   html, Content-Length framing
  /chunked  html, Transfer-Encoding: chunked (split across several chunks)
  /eof      html, no length; body ends when the connection closes
  /nobody   html without </body>      (proxy must pass it through)
  /json     application/json          (proxy must not touch it)
  /gzip     gzip-encoded html if the request still has Accept-Encoding
  /psp/...  the file named by $SIS_PAGE (a saved SIS class-search page)
Every response echoes the request's Accept-Encoding in X-Saw-Accept-Encoding.
"""
import gzip
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SIS_PAGE = os.environ.get("SIS_PAGE")  # e.g. ../backend/samples/results_rendered.html

PAGE = (b"<html><head><title>COMP 15</title></head><body>"
        b"<h1>COMP 15 Data Structures</h1>" + b"<p>filler</p>" * 2000 +
        b"</body></html>")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def common(self, ctype):
        self.send_header("Content-Type", ctype)
        self.send_header("X-Saw-Accept-Encoding",
                         self.headers.get("Accept-Encoding", "<none>"))
        self.send_header("Content-Security-Policy", "style-src 'self'")

    def do_GET(self):
        p = self.path.split("?")[0]
        if p.startswith("/psp/") and SIS_PAGE:
            # a saved SIS class-search page, gzipped if the client allows it
            body = open(SIS_PAGE, "rb").read()
            gz = "gzip" in self.headers.get("Accept-Encoding", "")
            if gz:
                body = gzip.compress(body)
            self.send_response(200); self.common("text/html; charset=UTF-8")
            if gz:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body)
        elif p.startswith("/__copilot/"):
            self.send_error(500, "proxy should have answered this itself")
        elif p == "/course":
            self.send_response(200); self.common("text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(PAGE))); self.end_headers()
            self.wfile.write(PAGE)
        elif p == "/chunked":
            self.send_response(200); self.common("text/html")
            self.send_header("Transfer-Encoding", "chunked"); self.end_headers()
            for i in range(0, len(PAGE), 7000):
                part = PAGE[i:i + 7000]
                self.wfile.write(b"%x\r\n%s\r\n" % (len(part), part))
            self.wfile.write(b"0\r\n\r\n")
        elif p == "/eof":
            self.send_response(200); self.common("text/html")
            self.send_header("Connection", "close"); self.end_headers()
            self.wfile.write(PAGE)
            self.close_connection = True
        elif p == "/nobody":
            body = b"<html><p>no closing body tag</p>"
            self.send_response(200); self.common("text/html")
            self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body)
        elif p == "/json":
            body = b'{"ok": true, "x": "</body>"}'
            self.send_response(200); self.common("application/json")
            self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body)
        elif p == "/gzip":
            if "gzip" in self.headers.get("Accept-Encoding", ""):
                body = gzip.compress(PAGE)
                self.send_response(200); self.common("text/html")
                self.send_header("Content-Encoding", "gzip")
            else:
                body = PAGE
                self.send_response(200); self.common("text/html")
            self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body)
        else:
            self.send_error(404)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8081
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
