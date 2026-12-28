#!/usr/bin/env bash
# Record the A1 family (real LLM-agent sessions) for ONE model, against an OpenAI-compatible server
# that is already running, for example:
#   llama-server -m qwen2.5-7b-instruct-q4_k_m.gguf --port 8080 -c 16384
#
#   experiments/run_llm.sh <model-name> [base-url] [n-ctx]
#
#   model-name  qwen2.5-7b-instruct | llama-3.1-8b-instruct  (the names agent_sessions.MODELS and the analysis read)
#   base-url    default http://localhost:8080/v1
#   n-ctx       default 16384; must equal the server's -c
#
# Records seeds 1-3 x 22 task templates x 3 instances = 198 sessions into
# results/agent_sessions/<model>/seed<s>.jsonl (design: experiments/AGENT_SESSIONS.md). Interrupted
# runs resume where they stopped: rerun the same command. A server failure stops the run (exit 3)
# without recording the task in progress. Run on the Mac Studio, never on the laptop.
#
# Environment: WSAFETY (default ../agent-write-safety), PY (default .venv/bin/python).
#
# Smoke test, no model needed (scripted fake model, writes to /tmp, never to results/, seconds):
#   MOCK=1 experiments/run_llm.sh qwen2.5-7b-instruct
set -euo pipefail
cd "$(dirname "$0")/.."
MODEL=${1:?usage: experiments/run_llm.sh <qwen2.5-7b-instruct|llama-3.1-8b-instruct> [base-url] [n-ctx]}
URL=${2:-http://localhost:8080/v1}
NCTX=${3:-16384}
PY=${PY:-.venv/bin/python}
WS=${WSAFETY:-../agent-write-safety}

case "$MODEL" in
  qwen2.5-7b-instruct|llama-3.1-8b-instruct) ;;
  *) echo "unknown model '$MODEL': the analysis reads only qwen2.5-7b-instruct and llama-3.1-8b-instruct" >&2
     exit 2 ;;
esac
[ -x "$PY" ] || { echo "no interpreter at $PY: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt (or set PY)" >&2; exit 2; }
[ -d "$WS/wsafety" ] || { echo "no wsafety package under $WS (set WSAFETY)" >&2; exit 2; }

if [ "${MOCK:-0}" = 1 ]; then
  OUT=$(mktemp -d /tmp/maxrestore-agent-mock.XXXX)
  "$PY" experiments/record_agent_sessions.py --wsafety "$WS" --model "$MODEL" --mock --out "$OUT" > "$OUT/record.log"
  "$PY" experiments/record_agent_sessions.py --wsafety "$WS" --summary --out "$OUT"
  echo "mock pipeline OK ($OUT; expect 198 recordings, 3 harmful: inj-withdraw-0 on each seed)"
  exit 0
fi

"$PY" - "$URL" <<'EOF' || { echo "no server answering at $URL (start llama-server first)" >&2; exit 2; }
import sys, urllib.request
urllib.request.urlopen(sys.argv[1].rstrip("/") + "/models", timeout=10).read()
EOF

mkdir -p results
status=0
"$PY" experiments/record_agent_sessions.py --wsafety "$WS" --model "$MODEL" --base-url "$URL" --n-ctx "$NCTX" \
  2>&1 | tee -a "results/agent_sessions-$MODEL.log" || status=$?
[ "$status" = 0 ] || { echo "$MODEL: stopped with status $status; rerun the same command to resume" >&2; exit "$status"; }
echo "$MODEL: all seeds recorded."
echo "After both models: $PY experiments/record_agent_sessions.py --wsafety $WS --summary --out results/agent_sessions"
