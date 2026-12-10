#!/usr/bin/env bash
# Start everything for the demo: backend (localhost:5000) + proxy (port 9099).
#   ./run.sh            build + start both; Ctrl+C stops both
#   ./run.sh --pull     git pull first
#
# The LLM key is read from the environment or from a local .env file
# (gitignored), e.g.:   echo "LLMPROXY_API_KEY=..." > .env
# Without a key the blurb falls back to a template.
set -u
cd "$(dirname "$0")"

[ "${1:-}" = "--pull" ] && git pull --ff-only

if [ -f .env ]; then set -a; . ./.env; set +a; fi
if [ -f backend/.env ]; then set -a; . ./backend/.env; set +a; fi
if [ -z "${LLMPROXY_API_KEY:-}" ] && [ -z "${OPENAI_API_KEY:-}" ]; then
  echo "!! No LLMPROXY_API_KEY / OPENAI_API_KEY: blurbs will use the template, not the AI."
fi

# Pick a Python that has Flask + BeautifulSoup (backend/.venv, conda's python, or python3).
PY=""
for c in "$PWD/backend/.venv/bin/python" python python3; do
  if command -v "$c" >/dev/null && "$c" -c "import flask, bs4" 2>/dev/null; then PY=$c; break; fi
done
if [ -z "$PY" ]; then
  echo "No Python with flask + beautifulsoup4. Run:  python -m pip install -r backend/requirements.txt"
  exit 1
fi

for f in proxy/proxy_ca.crt proxy/proxy_ca.key; do
  [ -f "$f" ] || { echo "Missing $f (copy your CA files into proxy/)"; exit 1; }
done

echo "== building proxy"
(cd proxy && make) || { echo "Build failed. Try: sudo apt install -y libssl-dev"; exit 1; }

# Free the ports if an old run is still around.
for port in 5000 9099; do
  pid=""
  if command -v fuser >/dev/null 2>&1; then
    pid=$(fuser "$port"/tcp 2>/dev/null | tr -d ' ')
  elif command -v lsof >/dev/null 2>&1; then
    pid=$(lsof -ti :"$port" 2>/dev/null | tr '\n' ' ')
  fi
  [ -n "$pid" ] && { echo "== stopping old process on :$port"; kill $pid 2>/dev/null; sleep 0.5; }
done

cleanup() { echo; echo "== stopping"; kill "${BACK:-}" "${PROXY:-}" 2>/dev/null; wait 2>/dev/null; }
trap cleanup EXIT INT TERM

echo "== loading Seat Pulse demo history"
(cd backend && "$PY" seats.py seed) || echo "!! Seat Pulse seed failed (sidebar still works)"

echo "== starting backend ($PY)"
(cd backend && exec "$PY" app.py) &
BACK=$!

for i in $(seq 1 30); do
  curl -sf --noproxy '*' http://127.0.0.1:5000/health >/dev/null 2>&1 && break
  kill -0 "$BACK" 2>/dev/null || { echo "Backend died on startup"; exit 1; }
  sleep 0.5
done
curl -sf --noproxy '*' http://127.0.0.1:5000/health >/dev/null || { echo "Backend never came up"; exit 1; }
echo "== backend OK"

echo "== starting proxy on :9099  (Firefox: HTTP+HTTPS proxy localhost:9099)"
cd proxy
./proxy 9099 proxy_ca.crt proxy_ca.key &
PROXY=$!
sleep 1
kill -0 "$PROXY" 2>/dev/null || { echo "Proxy died on startup"; exit 1; }

echo "== ready. Open SIS > Search for Classes and click the Copilot button. Ctrl+C to stop."
wait "$PROXY"
