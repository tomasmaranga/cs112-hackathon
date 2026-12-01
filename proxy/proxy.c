#define _GNU_SOURCE


#include <arpa/inet.h>
#include <ctype.h>
#include <errno.h>
#include <netdb.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>
#include <assert.h>
#include <strings.h>
#include <time.h>

#include <pthread.h>
#include <signal.h>

#include <openssl/ssl.h>
#include <openssl/err.h>
#include <openssl/pem.h>
#include <openssl/x509.h>
#include <openssl/x509v3.h>

#define BUFFER_SIZE 8192

/* ======================================================================
 * SIS Course Copilot config
 *
 * COPILOT_HOSTS         comma-separated host list. A host matches if it is
 *                       equal to an entry or is a subdomain of it.
 *                       Default: "tufts.edu"
 * COPILOT_PATHS         comma-separated substrings; the request path must
 *                       contain one of them (case-insensitive). Empty = any.
 * COPILOT_BACKEND_PORT  port of the Python backend on 127.0.0.1. Default 5000.
 * COPILOT_TIMEOUT       seconds to wait for the backend. Default 10.
 *
 * The backend gets the page and decides whether it is a course page. If it
 * returns an empty body (or 204, or any error), the page is relayed untouched.
 * ====================================================================== */

#define COPILOT_MAX_BODY   (32 * 1024 * 1024)   /* biggest page we buffer   */
#define COPILOT_MAX_FRAG   (4 * 1024 * 1024)    /* biggest backend response */

static char g_hosts[1024] = "sis.it.tufts.edu";
static char g_paths[1024] = "tab=TFP_CLASS_SEARCH";
static char g_js_path[1024] = "copilot.js";
static int  g_backend_port = 5000;
static int  g_backend_timeout = 10;

/* What goes before </body> on a matched page. The script then talks to the
 * proxy through /__copilot/... on the page's own origin. */
static const char COPILOT_TAG[] =
    "<script src=\"/__copilot/copilot.js\"></script>";
#define COPILOT_PREFIX "/__copilot/"
#define COPILOT_MAX_REQ (1024 * 1024)

static void copilot_config_init(void) {
    const char *v;
    if ((v = getenv("COPILOT_HOSTS")) != NULL)
        snprintf(g_hosts, sizeof(g_hosts), "%s", v);
    if ((v = getenv("COPILOT_PATHS")) != NULL)
        snprintf(g_paths, sizeof(g_paths), "%s", v);
    if ((v = getenv("COPILOT_JS")) != NULL)
        snprintf(g_js_path, sizeof(g_js_path), "%s", v);
    if ((v = getenv("COPILOT_BACKEND_PORT")) != NULL && atoi(v) > 0)
        g_backend_port = atoi(v);
    if ((v = getenv("COPILOT_TIMEOUT")) != NULL && atoi(v) > 0)
        g_backend_timeout = atoi(v);
    fprintf(stderr, "[copilot] hosts=\"%s\" paths=\"%s\" backend=127.0.0.1:%d\n",
            g_hosts, g_paths[0] ? g_paths : "(any)", g_backend_port);
}

/* Calls fn(entry, len, ctx) for every non-empty comma-separated entry;
 * returns 1 as soon as fn does. */
static int list_any(const char *list,
                    int (*fn)(const char *, size_t, const void *),
                    const void *ctx) {
    const char *p = list;
    while (*p) {
        while (*p == ',' || *p == ' ') p++;
        const char *e = p;
        while (*e && *e != ',') e++;
        size_t len = e - p;
        while (len > 0 && p[len - 1] == ' ') len--;
        if (len > 0 && fn(p, len, ctx)) return 1;
        p = e;
    }
    return 0;
}

static int host_entry_match(const char *e, size_t elen, const void *ctx) {
    const char *host = ctx;
    size_t hlen = strlen(host);
    if (hlen == elen) return strncasecmp(host, e, elen) == 0;
    return hlen > elen && host[hlen - elen - 1] == '.' &&
           strncasecmp(host + hlen - elen, e, elen) == 0;
}

static int path_entry_match(const char *e, size_t elen, const void *ctx) {
    char needle[256];
    if (elen >= sizeof(needle)) elen = sizeof(needle) - 1;
    memcpy(needle, e, elen);
    needle[elen] = '\0';
    return strcasestr((const char *)ctx, needle) != NULL;
}

static int copilot_host(const char *host) {
    return list_any(g_hosts, host_entry_match, host);
}

static int copilot_wants(const char *host, const char *path) {
    if (!copilot_host(host)) return 0;
    if (g_paths[0] == '\0') return 1;
    return list_any(g_paths, path_entry_match, path);
}

// aka socket + ssl
struct endpoint { int fd; SSL *ssl; };

static int ep_read(struct endpoint *e, char *buf, int cap) {
    if (e->ssl) {
        int n = SSL_read(e->ssl, buf, cap);
        if (n > 0) return n;
        int err = SSL_get_error(e->ssl, n);
        if (err == SSL_ERROR_WANT_READ || err == SSL_ERROR_WANT_WRITE) return 0;
        return -1;
    }
    ssize_t n = recv(e->fd, buf, cap, 0);
    if (n > 0) {
        return (int)n;
    }
    return -1;
}

static int ep_write_all(struct endpoint *e, const char *p, size_t n) {
    while (n > 0) {
        int chunk = n > 65536 ? 65536 : (int)n;
        int w;
        if (e->ssl) {
            w = SSL_write(e->ssl, p, chunk);
        } else {
            ssize_t s = send(e->fd, p, chunk, 0);
            if (s > 0) {
                w = (int)s;
            } else {
                w = -1;
            }
        }
        if (w <= 0) return -1;
        p += w;
        n -= w;
    }
    return 0;
}

static int ep_pending(struct endpoint *e) {
    return e->ssl ? SSL_pending(e->ssl) > 0 : 0;
}

/* ---------------------------------------------------------------------- */
/* Per-connection state                                                    */
/* ---------------------------------------------------------------------- */

enum rstate { R_HDR = 0, R_LEN, R_CHUNK_SIZE, R_CHUNK_DATA, R_CHUNK_TRAILER, R_EOF };
enum qstate { Q_HDR = 0, Q_BODY, Q_RAW, Q_LOCAL };

/* What we remember about each request until its response arrives. */
struct req_info {
    int intercept;
    int head;
    char host[256];
    char path[2048];
};

#define REQ_QUEUE 32

struct req_parser {
    enum qstate st;
    char hdr[65537];
    size_t hlen;
    long long remaining;
};

struct resp_parser {
    enum rstate st;
    char hdr[65536];
    size_t hlen;
    long long remaining;
    char line[256];
    size_t llen;

    /* Copilot buffering of one intercepted response */
    int buffering;
    char *saved_hdr;          /* original response headers incl. \r\n\r\n */
    size_t saved_hlen;
    char *body;               /* de-chunked body                          */
    size_t blen, bcap;
    struct req_info req;      /* the request this response answers       */
};

struct conn_state {
    struct req_parser rq;
    struct resp_parser rp;
    struct req_info q[REQ_QUEUE];
    int qhead, qcount;
    char default_host[256];

    /* a /__copilot/... request the proxy answers itself */
    char local_path[2048];
    char *lbody;
    size_t llen, lneed;
};

static void cs_free(struct conn_state *cs) {
    free(cs->rp.saved_hdr);
    free(cs->rp.body);
    free(cs->lbody);
    free(cs);
}

static int get_header(const char *h, size_t len, const char *name,
                      char *out, size_t outsz) {
    size_t nlen = strlen(name);
    const char *p = h, *end = h + len;
    while (p < end) {
        const char *eol = memmem(p, end - p, "\r\n", 2);
        if (eol == NULL) break;
        if ((size_t)(eol - p) > nlen && strncasecmp(p, name, nlen) == 0 &&
            p[nlen] == ':') {
            const char *v = p + nlen + 1;
            while (v < eol && (*v == ' ' || *v == '\t')) v++;
            size_t vlen = eol - v;
            if (vlen >= outsz) vlen = outsz - 1;
            memcpy(out, v, vlen);
            out[vlen] = '\0';
            return 1;
        }
        p = eol + 2;
    }
    return 0;
}

/* Is this header line ("Name: value", no CRLF) the header `name`? */
static int line_is(const char *line, size_t len, const char *name) {
    size_t nl = strlen(name);
    return len > nl && strncasecmp(line, name, nl) == 0 && line[nl] == ':';
}

/* ---------------------------------------------------------------------- */
/* Request side: track host/path per request, strip Accept-Encoding        */
/* ---------------------------------------------------------------------- */

static int local_respond(struct conn_state *cs, struct endpoint *cli);

static int finish_request(struct conn_state *cs, struct endpoint *to,
                          struct endpoint *cli) {
    struct req_parser *rq = &cs->rq;
    char *h = rq->hdr;
    size_t len = rq->hlen;
    rq->hlen = 0;
    h[len] = '\0';

    struct req_info ri;
    memset(&ri, 0, sizeof(ri));

    char method[16] = "", target[2048] = "";
    sscanf(h, "%15s %2047s", method, target);
    ri.head = strcasecmp(method, "HEAD") == 0;

    /* Host: from the Host header, else the CONNECT target. Drop the port. */
    if (!get_header(h, len, "Host", ri.host, sizeof(ri.host)))
        snprintf(ri.host, sizeof(ri.host), "%s", cs->default_host);
    char *colon = strchr(ri.host, ':');
    if (colon) *colon = '\0';

    /* Path: origin-form as is; absolute-form -> strip scheme://authority. */
    const char *path = target;
    if (strncasecmp(target, "http://", 7) == 0 ||
        strncasecmp(target, "https://", 8) == 0) {
        path = strchr(strstr(target, "://") + 3, '/');
        if (path == NULL) path = "/";
    }
    snprintf(ri.path, sizeof(ri.path), "%s", path);

    /* /__copilot/... on a Copilot host: answered by the proxy, never sent
     * to SIS. Collect the request body (if any) first. */
    if (strncmp(ri.path, COPILOT_PREFIX, strlen(COPILOT_PREFIX)) == 0 &&
        copilot_host(ri.host)) {
        char cl[32];
        long long need = 0;
        if (get_header(h, len, "Content-Length", cl, sizeof(cl)))
            need = strtoll(cl, NULL, 10);
        if (need < 0 || need > COPILOT_MAX_REQ) return -1;
        snprintf(cs->local_path, sizeof(cs->local_path), "%s", ri.path);
        free(cs->lbody);
        cs->lbody = malloc(need + 1);
        if (cs->lbody == NULL) return -1;
        cs->llen = 0;
        cs->lneed = (size_t)need;
        if (need > 0) {
            rq->st = Q_LOCAL;
            return 0;
        }
        rq->st = Q_HDR;
        return local_respond(cs, cli);
    }

    ri.intercept = (strcasecmp(method, "GET") == 0 ||
                    strcasecmp(method, "POST") == 0) &&
                   copilot_wants(ri.host, ri.path);

    /* Request body framing, so we know where the next request starts. */
    char val[128];
    if (get_header(h, len, "Transfer-Encoding", val, sizeof(val)) &&
        strcasestr(val, "chunked")) {
        rq->st = Q_RAW;  /* rare from browsers: stop parsing this conn */
    } else if (get_header(h, len, "Content-Length", val, sizeof(val)) &&
               strtoll(val, NULL, 10) > 0) {
        rq->remaining = strtoll(val, NULL, 10);
        rq->st = Q_BODY;
    } else {
        rq->st = Q_HDR;
    }

    if (cs->qcount >= REQ_QUEUE) return -1;
    cs->q[(cs->qhead + cs->qcount) % REQ_QUEUE] = ri;
    cs->qcount++;

    if (!ri.intercept) return ep_write_all(to, h, len);

    fprintf(stderr, "[copilot] watching %s %s%s\n", method, ri.host, ri.path);

    /* Forward headers minus Accept-Encoding (so the body comes back plain)
     * and conditional headers (so we get a fresh 200 to inject into, not a
     * 304 for a cached copy). */
    const char *p = h, *end = h + len;
    while (p < end) {
        const char *eol = memmem(p, end - p, "\r\n", 2);
        if (eol == NULL) eol = end - 2;
        size_t ll = eol - p;
        if (!line_is(p, ll, "Accept-Encoding") &&
            !line_is(p, ll, "If-None-Match") &&
            !line_is(p, ll, "If-Modified-Since")) {
            if (ep_write_all(to, p, ll + 2) < 0) return -1;
        }
        p = eol + 2;
    }
    return 0;
}

static int req_feed(struct conn_state *cs, const char *d, size_t n,
                    struct endpoint *to, struct endpoint *cli) {
    struct req_parser *rq = &cs->rq;
    size_t i = 0, span = 0;

    while (i < n) {
        switch (rq->st) {
        case Q_HDR:
            if (i > span && ep_write_all(to, d + span, i - span) < 0) return -1;
            while (i < n && rq->st == Q_HDR) {
                if (rq->hlen >= sizeof(rq->hdr) - 1) {
                    /* absurd headers: give up parsing, pass through */
                    if (ep_write_all(to, rq->hdr, rq->hlen) < 0) return -1;
                    rq->hlen = 0;
                    rq->st = Q_RAW;
                    break;
                }
                rq->hdr[rq->hlen++] = d[i++];
                if (rq->hlen == 2 && memcmp(rq->hdr, "\r\n", 2) == 0) {
                    /* stray CRLF between requests */
                    if (ep_write_all(to, rq->hdr, 2) < 0) return -1;
                    rq->hlen = 0;
                } else if (rq->hlen >= 4 &&
                           memcmp(rq->hdr + rq->hlen - 4, "\r\n\r\n", 4) == 0) {
                    if (finish_request(cs, to, cli) < 0) return -1;
                }
            }
            span = i;
            break;

        case Q_LOCAL: {
            size_t take = n - i;
            if (take > cs->lneed - cs->llen) take = cs->lneed - cs->llen;
            memcpy(cs->lbody + cs->llen, d + i, take);
            cs->llen += take;
            i += take;
            span = i;  /* consumed by us, not forwarded */
            if (cs->llen == cs->lneed) {
                rq->st = Q_HDR;
                if (local_respond(cs, cli) < 0) return -1;
            }
            break;
        }

        case Q_BODY: {
            size_t take = n - i;
            if ((long long)take > rq->remaining) take = (size_t)rq->remaining;
            i += take;
            rq->remaining -= take;
            if (rq->remaining == 0) rq->st = Q_HDR;
            break;
        }

        case Q_RAW:
            i = n;
            break;
        }
    }
    if (i > span && ep_write_all(to, d + span, i - span) < 0) return -1;
    return 0;
}

/* ---------------------------------------------------------------------- */
/* Backend call: POST the page to 127.0.0.1:<port>/enrich                  */
/* ---------------------------------------------------------------------- */

/* Decode a chunked body in place. Returns new length, or -1 if malformed. */
static long long dechunk(char *b, size_t len) {
    size_t r = 0, w = 0;
    for (;;) {
        char *eol = memmem(b + r, len - r, "\r\n", 2);
        if (eol == NULL) return -1;
        long long sz = strtoll(b + r, NULL, 16);
        r = (eol - b) + 2;
        if (sz <= 0) return (long long)w;
        if ((size_t)sz > len - r) return -1;
        memmove(b + w, b + r, sz);
        w += sz;
        r += sz + 2;
        if (r > len) return -1;
    }
}

/* On success returns 0 and sets frag/flen to the fragment inside raw,
 * which the caller frees. Any failure returns -1 (caller relays untouched). */
static int copilot_enrich(const char *query, const char *body,
                          size_t blen, char **raw, const char **frag,
                          size_t *flen) {
    *raw = NULL;
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) return -1;

    struct timeval tv = { g_backend_timeout, 0 };
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));

    struct sockaddr_in a;
    memset(&a, 0, sizeof(a));
    a.sin_family = AF_INET;
    a.sin_port = htons((unsigned short)g_backend_port);
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (connect(fd, (struct sockaddr *)&a, sizeof(a)) < 0) {
        fprintf(stderr, "[copilot] backend unreachable (%s), passing page through\n",
                strerror(errno));
        close(fd);
        return -1;
    }

    char req[8192];
    int n = snprintf(req, sizeof(req),
                     "POST /enrich?%s HTTP/1.1\r\n"
                     "Host: 127.0.0.1:%d\r\n"
                     "Content-Type: text/html; charset=utf-8\r\n"
                     "Content-Length: %zu\r\n"
                     "Connection: close\r\n\r\n",
                     query, g_backend_port, blen);
    struct endpoint be = { fd, NULL };
    if (n < 0 || (size_t)n >= sizeof(req) ||
        ep_write_all(&be, req, n) < 0 || ep_write_all(&be, body, blen) < 0) {
        fprintf(stderr, "[copilot] failed sending page to backend\n");
        close(fd);
        return -1;
    }

    size_t cap = 65536, len = 0;
    char *buf = malloc(cap);
    if (buf == NULL) { close(fd); return -1; }
    for (;;) {
        if (len == cap) {
            if (cap >= COPILOT_MAX_FRAG) break;
            char *nb = realloc(buf, cap * 2);
            if (nb == NULL) break;
            buf = nb;
            cap *= 2;
        }
        ssize_t r = recv(fd, buf + len, cap - len, 0);
        if (r == 0) break;
        if (r < 0) {
            if (errno == EINTR) continue;
            fprintf(stderr, "[copilot] backend read failed/timed out (%s)\n",
                    strerror(errno));
            free(buf);
            close(fd);
            return -1;
        }
        len += r;
    }
    close(fd);

    char *he = memmem(buf, len, "\r\n\r\n", 4);
    int status = 0;
    if (he == NULL || sscanf(buf, "HTTP/%*s %d", &status) != 1 || status != 200) {
        if (status != 204)
            fprintf(stderr, "[copilot] backend returned status %d, passing through\n",
                    status);
        free(buf);
        return -1;
    }
    size_t hl = (he - buf) + 4;
    char *b = he + 4;
    size_t bl = len - hl;

    char val[128];
    if (get_header(buf, hl, "Transfer-Encoding", val, sizeof(val)) &&
        strcasestr(val, "chunked")) {
        long long d = dechunk(b, bl);
        if (d < 0) { free(buf); return -1; }
        bl = (size_t)d;
    } else if (get_header(buf, hl, "Content-Length", val, sizeof(val))) {
        long long cl = strtoll(val, NULL, 10);
        if (cl < 0 || (size_t)cl > bl) { free(buf); return -1; }
        bl = (size_t)cl;
    }

    *raw = buf;
    *frag = b;
    *flen = bl;
    return 0;
}

/* Last case-insensitive occurrence of `needle` in hay, or NULL. */
static const char *rfind_ci(const char *hay, size_t hlen, const char *needle) {
    size_t nl = strlen(needle);
    if (hlen < nl) return NULL;
    for (size_t i = hlen - nl + 1; i-- > 0;) {
        if (strncasecmp(hay + i, needle, nl) == 0) return hay + i;
    }
    return NULL;
}

static int body_append(struct resp_parser *rp, const char *d, size_t n) {
    if (n == 0) return 0;
    if (rp->blen + n > rp->bcap) {
        size_t nc = rp->bcap ? rp->bcap : 65536;
        while (nc < rp->blen + n) nc *= 2;
        if (nc > COPILOT_MAX_BODY) {
            fprintf(stderr, "[copilot] page too large to buffer, dropping\n");
            return -1;
        }
        char *nb = realloc(rp->body, nc);
        if (nb == NULL) return -1;
        rp->body = nb;
        rp->bcap = nc;
    }
    memcpy(rp->body + rp->blen, d, n);
    rp->blen += n;
    return 0;
}

/* The whole body is buffered: ask the backend, splice, send to browser.
 * If anything fails, the original body goes out unchanged. */
static int copilot_finalize(struct conn_state *cs, struct endpoint *to) {
    struct resp_parser *rp = &cs->rp;
    rp->buffering = 0;

    const char *body = rp->body ? rp->body : "";
    size_t blen = rp->blen;

    char *raw = NULL;
    const char *frag = COPILOT_TAG;
    size_t flen = sizeof(COPILOT_TAG) - 1;
    const char *at = rfind_ci(body, blen, "</body>");
    if (at == NULL)
        fprintf(stderr, "[copilot] no </body> in %s%s, passing through\n",
                rp->req.host, rp->req.path);
    int inject = at != NULL;
    size_t pos = inject ? (size_t)(at - body) : blen;
    if (!inject) flen = 0;

    /* Rebuild headers: same status line and headers, minus framing (and CSP,
     * so the injected inline styles aren't blocked), plus a fresh length. */
    const char *h = rp->saved_hdr;
    size_t hlen = rp->saved_hlen;
    char *out = malloc(hlen + 256);
    if (out == NULL) { free(raw); return -1; }
    size_t o = 0;

    const char *eol = memmem(h, hlen, "\r\n", 2);
    size_t first = (eol - h) + 2;
    memcpy(out, h, first);
    o = first;
    o += sprintf(out + o, "X-Proxy: CS112\r\nX-Copilot: %s\r\n",
                 inject ? "injected" : "passthrough");

    const char *p = h + first, *end = h + hlen - 2;  /* stop before final CRLF */
    while (p < end) {
        const char *e = memmem(p, end - p, "\r\n", 2);
        if (e == NULL) break;
        size_t ll = e - p;
        int drop = line_is(p, ll, "Content-Length") ||
                   line_is(p, ll, "Transfer-Encoding") ||
                   (inject && (line_is(p, ll, "Content-Security-Policy") ||
                               line_is(p, ll, "Content-Security-Policy-Report-Only")));
        if (!drop) {
            memcpy(out + o, p, ll + 2);
            o += ll + 2;
        }
        p = e + 2;
    }
    o += sprintf(out + o, "Content-Length: %zu\r\n\r\n", blen + flen);

    int rc = 0;
    if (ep_write_all(to, out, o) < 0 ||
        ep_write_all(to, body, pos) < 0 ||
        (flen > 0 && ep_write_all(to, frag, flen) < 0) ||
        ep_write_all(to, body + pos, blen - pos) < 0)
        rc = -1;

    if (inject)
        fprintf(stderr, "[copilot] injected script into %s%s\n",
                rp->req.host, rp->req.path);

    free(out);
    free(raw);
    free(rp->saved_hdr);
    rp->saved_hdr = NULL;
    rp->saved_hlen = 0;
    rp->blen = 0;
    return rc;
}

static int send_local(struct endpoint *cli, int status, const char *reason,
                      const char *ctype, const char *body, size_t blen) {
    char h[512];
    int n = snprintf(h, sizeof(h),
                     "HTTP/1.1 %d %s\r\n"
                     "Content-Type: %s\r\n"
                     "Content-Length: %zu\r\n"
                     "Cache-Control: no-store\r\n"
                     "X-Proxy: CS112\r\n\r\n",
                     status, reason, ctype, blen);
    if (ep_write_all(cli, h, n) < 0) return -1;
    return blen ? ep_write_all(cli, body, blen) : 0;
}

/* Answer a /__copilot/... request ourselves:
 *   GET  /__copilot/copilot.js          the injected script (read from disk,
 *                                       so it can be edited without rebuild)
 *   POST /__copilot/enrich?course=...   forwarded to backend /enrich
 */
static int local_respond(struct conn_state *cs, struct endpoint *cli) {
    const char *p = cs->local_path + strlen(COPILOT_PREFIX);
    int rc;

    if (strncmp(p, "copilot.js", 10) == 0) {
        FILE *f = fopen(g_js_path, "rb");
        if (f == NULL) {
            fprintf(stderr, "[copilot] cannot open %s\n", g_js_path);
            return send_local(cli, 404, "Not Found", "text/plain", "", 0);
        }
        char *js = malloc(COPILOT_MAX_REQ);
        size_t n = js ? fread(js, 1, COPILOT_MAX_REQ, f) : 0;
        fclose(f);
        rc = send_local(cli, 200, "OK", "application/javascript; charset=utf-8",
                        js ? js : "", n);
        free(js);
        return rc;
    }

    if (strncmp(p, "enrich", 6) == 0) {
        const char *q = strchr(cs->local_path, '?');
        char *raw = NULL;
        const char *frag = NULL;
        size_t flen = 0;
        fprintf(stderr, "[copilot] sidebar request %s\n", cs->local_path);
        if (copilot_enrich(q ? q + 1 : "", cs->lbody ? cs->lbody : "", cs->llen,
                           &raw, &frag, &flen) == 0 && flen > 0) {
            rc = send_local(cli, 200, "OK", "text/html; charset=utf-8", frag, flen);
        } else {
            rc = send_local(cli, 502, "Bad Gateway", "text/plain", "", 0);
        }
        free(raw);
        return rc;
    }

    return send_local(cli, 404, "Not Found", "text/plain", "", 0);
}

/* ---------------------------------------------------------------------- */
/* Response side                                                           */
/* ---------------------------------------------------------------------- */

static int finish_headers(struct conn_state *cs, struct endpoint *to) {
    struct resp_parser *rp = &cs->rp;
    char *h = rp->hdr;
    size_t len = rp->hlen;
    rp->hlen = 0;

    char *eol = memmem(h, len, "\r\n", 2);
    size_t first = (eol - h) + 2;
    int status = 0;
    sscanf(h, "HTTP/%*s %d", &status);

    if (status < 200) {
        /* 1xx: interim, the real response for this request is still coming */
        if (ep_write_all(to, h, len) < 0) return -1;
        rp->st = R_HDR;
        return 0;
    }

    struct req_info ri;
    memset(&ri, 0, sizeof(ri));
    if (cs->qcount > 0) {
        ri = cs->q[cs->qhead];
        cs->qhead = (cs->qhead + 1) % REQ_QUEUE;
        cs->qcount--;
    }

    char val[128];
    long long cl = -1;
    if (ri.head || status == 204 || status == 304) {
        rp->st = R_HDR;
    } else if (get_header(h, len, "Transfer-Encoding", val, sizeof(val)) &&
               strcasestr(val, "chunked")) {
        rp->st = R_CHUNK_SIZE;
        rp->llen = 0;
    } else if (get_header(h, len, "Content-Length", val, sizeof(val))) {
        cl = strtoll(val, NULL, 10);
        rp->remaining = cl;
        rp->st = rp->remaining > 0 ? R_LEN : R_HDR;
    } else {
        rp->st = R_EOF;
    }

    if (ri.intercept && status == 200 && rp->st != R_HDR &&
        cl <= COPILOT_MAX_BODY) {
        int html = get_header(h, len, "Content-Type", val, sizeof(val)) &&
                   strcasestr(val, "text/html") != NULL;
        int encoded = get_header(h, len, "Content-Encoding", val, sizeof(val)) &&
                      strcasecmp(val, "identity") != 0;
        if (html && !encoded) {
            rp->saved_hdr = malloc(len);
            if (rp->saved_hdr == NULL) return -1;
            memcpy(rp->saved_hdr, h, len);
            rp->saved_hlen = len;
            rp->blen = 0;
            rp->req = ri;
            rp->buffering = 1;
            return 0;  /* headers go out later, from copilot_finalize */
        }
        if (html && encoded)
            fprintf(stderr, "[copilot] %s%s came back encoded (%s), passing through\n",
                    ri.host, ri.path, val);
    }

    if (ep_write_all(to, h, first) < 0) return -1;
    if (ep_write_all(to, "X-Proxy: CS112\r\n", 16) < 0) return -1;
    if (ep_write_all(to, h + first, len - first) < 0) return -1;
    return 0;
}

static int resp_feed(struct conn_state *cs, const char *d, size_t n,
                     struct endpoint *to) {
    struct resp_parser *rp = &cs->rp;
    size_t i = 0, span = 0;

    while (i < n) {
        int buf = rp->buffering;  /* bytes consumed while buffering aren't relayed */
        switch (rp->st) {
        case R_HDR:
            if (i > span && ep_write_all(to, d + span, i - span) < 0) return -1;
            while (i < n && rp->st == R_HDR) {
                if (rp->hlen >= sizeof(rp->hdr)) return -1;
                rp->hdr[rp->hlen++] = d[i++];
                if (rp->hlen >= 4 &&
                    memcmp(rp->hdr + rp->hlen - 4, "\r\n\r\n", 4) == 0) {
                    if (finish_headers(cs, to) < 0) return -1;
                }
            }
            span = i;
            break;

        case R_LEN:
        case R_CHUNK_DATA: {
            size_t take = n - i;
            if ((long long)take > rp->remaining) take = (size_t)rp->remaining;
            if (buf) {
                size_t data = take;
                if (rp->st == R_CHUNK_DATA) {
                    /* remaining counts the chunk's trailing CRLF; skip it */
                    long long avail = rp->remaining - 2;
                    if (avail < 0) avail = 0;
                    if ((long long)data > avail) data = (size_t)avail;
                }
                if (body_append(rp, d + i, data) < 0) return -1;
            }
            i += take;
            rp->remaining -= take;
            if (buf) span = i;
            if (rp->remaining == 0) {
                if (rp->st == R_LEN) {
                    rp->st = R_HDR;
                    if (buf && copilot_finalize(cs, to) < 0) return -1;
                } else {
                    rp->st = R_CHUNK_SIZE;
                }
            }
            break;
        }

        case R_CHUNK_SIZE:
        case R_CHUNK_TRAILER: {
            char c = d[i++];
            if (buf) span = i;
            if (rp->llen < sizeof(rp->line) - 1) rp->line[rp->llen++] = c;
            if (c == '\n') {
                rp->line[rp->llen] = '\0';
                if (rp->st == R_CHUNK_SIZE) {
                    long long sz = strtoll(rp->line, NULL, 16);
                    if (sz == 0) {
                        rp->st = R_CHUNK_TRAILER;
                    } else {
                        rp->remaining = sz + 2;
                        rp->st = R_CHUNK_DATA;
                    }
                } else if (rp->llen <= 2) {
                    rp->st = R_HDR;
                    if (buf && copilot_finalize(cs, to) < 0) return -1;
                }
                rp->llen = 0;
            }
            break;
        }

        case R_EOF:
            if (buf) {
                if (body_append(rp, d + i, n - i) < 0) return -1;
                span = n;
            }
            i = n;
            break;
        }
    }
    if (i > span && ep_write_all(to, d + span, i - span) < 0) return -1;
    return 0;
}


static void relay(struct endpoint *cli, struct endpoint *srv,
                  const char *initial, size_t initial_len,
                  const char *default_host) {
    struct conn_state *cs = calloc(1, sizeof(*cs));
    if (cs == NULL) return;
    snprintf(cs->default_host, sizeof(cs->default_host), "%s", default_host);
    char buf[BUFFER_SIZE];

    if (initial_len > 0 && req_feed(cs, initial, initial_len, srv, cli) < 0) goto out;

    int maxfd = cli->fd > srv->fd ? cli->fd : srv->fd;
    for (;;) {
        int c_ready = ep_pending(cli);
        int s_ready = ep_pending(srv);

        if (!c_ready && !s_ready) {
            fd_set rfds;
            FD_ZERO(&rfds);
            FD_SET(cli->fd, &rfds);
            FD_SET(srv->fd, &rfds);
            if (select(maxfd + 1, &rfds, NULL, NULL, NULL) < 0) goto out;
            c_ready = FD_ISSET(cli->fd, &rfds);
            s_ready = FD_ISSET(srv->fd, &rfds);
        }

        if (c_ready) {
            int n = ep_read(cli, buf, sizeof(buf));
            if (n < 0) goto out;
            if (n > 0 && req_feed(cs, buf, n, srv, cli) < 0) goto out;
        }
        if (s_ready) {
            int n = ep_read(srv, buf, sizeof(buf));
            if (n < 0) {
                /* Server closed. A close-delimited page we were buffering is
                 * now complete (or truncated): send what we have. */
                if (cs->rp.buffering) copilot_finalize(cs, cli);
                goto out;
            }
            if (n > 0 && resp_feed(cs, buf, n, cli) < 0) goto out;
        }
    }
out:
    cs_free(cs);
}


X509 *make_leaf_cert(const char *host, X509 *ca_cert, EVP_PKEY *ca_key,
                     EVP_PKEY *leaf_key) {
    X509 *cert = X509_new();
    if (cert == NULL) return NULL;

    X509_set_version(cert, 2);

    static long serial_counter = 0;
    long seq = __atomic_fetch_add(&serial_counter, 1, __ATOMIC_RELAXED);
    long serial = ((long)time(NULL) << 16) | (seq & 0xFFFF);
    ASN1_INTEGER_set(X509_get_serialNumber(cert), serial);

    X509_gmtime_adj(X509_getm_notBefore(cert), -86400L);
    X509_gmtime_adj(X509_getm_notAfter(cert), 365L * 86400L);

    X509_set_pubkey(cert, leaf_key);

    X509_NAME *name = X509_get_subject_name(cert);
    if (strlen(host) <= 64) {
        X509_NAME_add_entry_by_txt(name, "CN", MBSTRING_ASC,
                                   (const unsigned char *)host, -1, -1, 0);
    }

    X509_set_issuer_name(cert, X509_get_subject_name(ca_cert));

    char san[300];
    struct in6_addr tmp;
    int is_ip = inet_pton(AF_INET, host, &tmp) == 1 ||
                inet_pton(AF_INET6, host, &tmp) == 1;
    snprintf(san, sizeof(san), "%s:%s", is_ip ? "IP" : "DNS", host);

    X509V3_CTX v3ctx;
    X509V3_set_ctx_nodb(&v3ctx);
    X509V3_set_ctx(&v3ctx, ca_cert, cert, NULL, NULL, 0);
    X509_EXTENSION *ext = X509V3_EXT_conf_nid(NULL, &v3ctx,
                                              NID_subject_alt_name, san);
    if (ext == NULL) {
        ERR_print_errors_fp(stderr);
        X509_free(cert);
        return NULL;
    }
    X509_add_ext(cert, ext, -1);
    X509_EXTENSION_free(ext);

    // 3i: sign with the CA's private key
    if (X509_sign(cert, ca_key, EVP_sha256()) <= 0) {
        ERR_print_errors_fp(stderr);
        X509_free(cert);
        return NULL;
    }

    return cert;
}

int connect_to_remote(const char *host, const char *port) {
    struct addrinfo hints, *res, *p;
    int sockfd = -1;

    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_UNSPEC;
    hints.ai_socktype = SOCK_STREAM;

    if (getaddrinfo(host, port, &hints, &res) != 0) {
        return -1;
    }

    for (p = res; p != NULL; p = p->ai_next) {
        sockfd = socket(p->ai_family, p->ai_socktype, p->ai_protocol);
        if (sockfd < 0) {
            continue;
        }

        if (connect(sockfd, p->ai_addr, p->ai_addrlen) == 0) {
            break;
        }
        close(sockfd);
        sockfd = -1;
    }

    freeaddrinfo(res);
    return sockfd;
}

static void handle_http(int client_fd, char *req, size_t req_len) {
    char method[16], url[2048], version[16];
    if (sscanf(req, "%15s %2047s %15s", method, url, version) != 3) return;
    if (strncasecmp(url, "http://", 7) != 0) return;

    char *hp = url + 7;
    const char *path = strchr(hp, '/');
    size_t hplen = path ? (size_t)(path - hp) : strlen(hp);
    char host[512];
    if (hplen >= sizeof(host)) return;
    memcpy(host, hp, hplen);
    host[hplen] = '\0';
    if (path == NULL) path = "/";

    char port[16] = "80";
    char *colon = strrchr(host, ':');
    if (colon != NULL) {
        *colon = '\0';
        snprintf(port, sizeof(port), "%s", colon + 1);
    }

    int remote_fd = connect_to_remote(host, port);
    if (remote_fd < 0) return;

    char *line_end = strstr(req, "\r\n");
    if (line_end == NULL) { close(remote_fd); return; }
    const char *headers = line_end + 2;
    size_t hdr_len = req_len - (headers - req);

    char out[BUFFER_SIZE + 4096];
    int n = snprintf(out, sizeof(out), "%s %s %s\r\nConnection: close\r\n",
                     method, path, version);
    if (n < 0 || (size_t)n + hdr_len > sizeof(out)) { close(remote_fd); return; }
    memcpy(out + n, headers, hdr_len);

    struct endpoint cli = { client_fd, NULL };
    struct endpoint srv = { remote_fd, NULL };
    relay(&cli, &srv, out, n + hdr_len, host);
    close(remote_fd);
}

void handle_client(int client_fd, SSL_CTX *server_ctx, SSL_CTX *client_ctx,
                   X509 *ca_cert, EVP_PKEY *ca_key, EVP_PKEY *leaf_key) {
    char buffer[BUFFER_SIZE];
    ssize_t num_bytes = read(client_fd, buffer, BUFFER_SIZE-1);
    if (num_bytes <= 0) {
        close(client_fd);
        return;
    }

    buffer[num_bytes] = '\0';

    char method[16];
    char target[256];
    char version[16];

    if (sscanf(buffer, "%15s %255s %15s", method, target, version) != 3) {
        close(client_fd);
        return;
    }

    if (strcmp(method, "CONNECT") != 0) {
        handle_http(client_fd, buffer, num_bytes);
        close(client_fd);
        return;
    }

    char host[256] = {0};
    char port[16] = "443";
    char *colon = strrchr(target, ':');
    if (colon != NULL) {
        size_t host_len = colon - target;
        if (host_len >= sizeof(host)) {
            close(client_fd);
            return;
        }
        strncpy(host, target, host_len);
        strncpy(port, colon + 1, sizeof(port) - 1);
    } else {
        strncpy(host, target, sizeof(host) - 1);
    }

    int remote_fd = connect_to_remote(host, port);
    if (remote_fd < 0) {
        // TODO: fix
        close(client_fd);
        return;
    }

    const char *ok_resp = "HTTP/1.1 200 Connection Established\r\n\r\n";
    if (send(client_fd, ok_resp, strlen(ok_resp), 0) < 0) {
        close(remote_fd);
        close(client_fd);
        return;
    }

    X509 *leaf = make_leaf_cert(host, ca_cert, ca_key, leaf_key);
    if (leaf == NULL) {
        close(remote_fd);
        close(client_fd);
        return;
    }


    SSL *client_ssl = SSL_new(server_ctx);
    SSL_use_certificate(client_ssl, leaf);
    SSL_use_PrivateKey(client_ssl, leaf_key);
    SSL_set_fd(client_ssl, client_fd);

    if (SSL_accept(client_ssl) <= 0) {
        fprintf(stderr, "SSL_accept failed for %s\n", host);
        ERR_print_errors_fp(stderr);
        SSL_free(client_ssl);
        X509_free(leaf);
        close(remote_fd);
        close(client_fd);
        return;
    }
    fprintf(stderr, "client handshake OK for %s\n", host);

    SSL *server_ssl = SSL_new(client_ctx);
    SSL_set_tlsext_host_name(server_ssl, host);   // SNI
    SSL_set_fd(server_ssl, remote_fd);

    if (SSL_connect(server_ssl) <= 0) {
        fprintf(stderr, "SSL_connect failed for %s\n", host);
        ERR_print_errors_fp(stderr);
        SSL_free(server_ssl);
        SSL_shutdown(client_ssl);
        SSL_free(client_ssl);
        X509_free(leaf);
        close(remote_fd);
        close(client_fd);
        return;
    }
    fprintf(stderr, "server handshake OK for %s\n", host);

    struct endpoint cli = { client_fd, client_ssl };
    struct endpoint srv = { remote_fd, server_ssl };
    relay(&cli, &srv, NULL, 0, host);

    SSL_shutdown(server_ssl);
    SSL_free(server_ssl);
    SSL_shutdown(client_ssl);
    SSL_free(client_ssl);
    X509_free(leaf);
    close(remote_fd);
    close(client_fd);
}


struct proxy_state {
    SSL_CTX *server_ctx, *client_ctx;
    X509 *ca_cert;
    EVP_PKEY *ca_key, *leaf_key;
};

struct conn_arg {
    int client_fd;
    struct proxy_state *st;
};

static void *client_thread(void *arg) {
    struct conn_arg *a = arg;
    handle_client(a->client_fd, a->st->server_ctx, a->st->client_ctx,
                  a->st->ca_cert, a->st->ca_key, a->st->leaf_key);
    free(a);
    return NULL;
}


int main(int argc, char *argv[]) {
    signal(SIGPIPE, SIG_IGN);
    if (argc != 4) {
        fprintf(stderr, "usage: %s <port> <ca.crt> <ca.key>\n", argv[0]);
        return 1;
    }
    unsigned port = atoi(argv[1]);
    copilot_config_init();

    FILE *f = fopen(argv[2], "r");
    assert(f != NULL);

    X509 *ca_cert = PEM_read_X509(f, NULL, NULL, NULL);
    if (ca_cert == NULL) {
        ERR_print_errors_fp(stderr);
        exit(1);
    }
    fclose(f);

    f = fopen(argv[3], "r");
    assert(f != NULL);

    EVP_PKEY *ca_key = PEM_read_PrivateKey(f, NULL, NULL, NULL);
    if (ca_key == NULL) {
        ERR_print_errors_fp(stderr);
        exit(1);
    }
    fclose(f);

    SSL_CTX *server_ctx = SSL_CTX_new(TLS_server_method());
    assert(server_ctx != NULL);

    SSL_CTX *client_ctx = SSL_CTX_new(TLS_client_method());
    assert(client_ctx != NULL);

    SSL_CTX_clear_mode(server_ctx, SSL_MODE_AUTO_RETRY);
    SSL_CTX_clear_mode(client_ctx, SSL_MODE_AUTO_RETRY);

    EVP_PKEY *leaf_key = EVP_RSA_gen(2048);
    if (leaf_key == NULL) {
        ERR_print_errors_fp(stderr);
        exit(1);
    }

    int sockfd = socket(AF_INET, SOCK_STREAM, 0);
    assert(sockfd >= 0);

    struct sockaddr_in serveraddr;
    bzero((char *)&serveraddr, sizeof(serveraddr));
    serveraddr.sin_family = AF_INET;
    serveraddr.sin_addr.s_addr = htonl(INADDR_ANY);
    serveraddr.sin_port = htons((unsigned short)port);

    int opt = 1;
    setsockopt(sockfd, SOL_SOCKET, SO_REUSEADDR, &opt, sizeof(opt));

    int res =
        bind(sockfd, (struct sockaddr *)&serveraddr, sizeof(serveraddr));
    assert(res >= 0);

    res = listen(sockfd, 16);
    assert(res == 0);

    static struct proxy_state st;
    st.server_ctx = server_ctx;
    st.client_ctx = client_ctx;
    st.ca_cert = ca_cert;
    st.ca_key = ca_key;
    st.leaf_key = leaf_key;

    for (;;) {
        int client_fd = accept(sockfd, NULL, NULL);
        if (client_fd < 0) continue;

        struct conn_arg *a = malloc(sizeof(*a));
        if (a == NULL) {
            close(client_fd);
            continue;
        }
        a->client_fd = client_fd;
        a->st = &st;

        pthread_t tid;
        if (pthread_create(&tid, NULL, client_thread, a) != 0) {
            close(client_fd);
            free(a);
            continue;
        }
        pthread_detach(tid);
    }

    close(sockfd);
    return 0;
}
