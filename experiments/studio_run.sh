#!/bin/sh
# Run every experiment of the paper on the Mac Studio (never on the laptop), in this order:
#   1. grid     run_all.py parts recovery, benign, scaling, stress (wsafety) and coupled (second workspace)
#   2. record   the A1 recordings: experiments/run_llm.sh for each model against a llama-server
#   3. agents   run_all.py --part agents: the recordings replayed in the 8 configurations, every method
#   4. analyze  analyze.py, as a check that the grid is complete (the paper's tables are written on the laptop)
#
# From the laptop, copy the companion and the write-safety release over, then start this script:
#   rsync -a Idea_4201_MaxSAT_Scoped_Recovery/companion/ studio:~/idea4201/companion/
#   rsync -a ~/git/agent-write-safety/ studio:~/idea4201/agent-write-safety/
#   ssh studio 'cd ~/idea4201/companion && QWEN_GGUF=~/models/qwen2.5-7b-instruct-q4_k_m.gguf \
#       LLAMA_GGUF=~/models/llama-3.1-8b-instruct-q4_k_m.gguf sh experiments/studio_run.sh ~/idea4201/agent-write-safety'
#
# The record stage needs a llama-server for each model, and the server must be started before run_llm.sh
# runs. With QWEN_GGUF and LLAMA_GGUF set (and llama-server on PATH, or LLAMA_SERVER=<path>), this script
# starts it for one model (port ${PORT:-8080}, -c 16384), waits until it answers, records, stops it, and
# does the same for the other model. Without them it stops after the grid and says so; then start the
# server by hand for each model, run experiments/run_llm.sh as in experiments/AGENT_SESSIONS.md, and
# finish with:  STAGES="agents analyze" sh experiments/studio_run.sh <ws>
# Recording never runs at the same time as the grid (the stages are sequential).
#
# STAGES (default "grid record agents analyze") picks stages; WORKERS (default 16) and WORK (scratch
# folder) as before. Every stage is resumable: a cell whose CSV exists is skipped, a recorded task is
# not recorded again; start the same command again after an interruption.
# When it has finished (results/run.log ends with "studio_run: all stages done"), copy the results back:
#   rsync -a --ignore-existing studio:~/idea4201/companion/results/ Idea_4201_MaxSAT_Scoped_Recovery/companion/results/
#   python3 Idea_4201_MaxSAT_Scoped_Recovery/companion/experiments/analyze.py \
#       --wsafety-results ~/git/agent-write-safety/results    # or set WSAFETY; without it the analysis exits 2
#
# It refuses to start while another Python job is running on the machine (set FORCE=1 to override).
set -eu
cd "$(dirname "$0")/.."
WS=${1:?usage: sh experiments/studio_run.sh <path to agent-write-safety>}
if [ "${FORCE:-0}" != 1 ] && ps -Ao command | grep -i '[p]ython' | grep -v "$(pwd)" | grep -q .; then
    echo "another Python job is running here; wait for it to finish (or FORCE=1)" >&2
    ps -Ao pid,etime,command | grep -i '[p]ython' | grep -v "$(pwd)" >&2
    exit 1
fi
[ -x .venv/bin/python ] || { python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt; }
mkdir -p results
WORK=${WORK:-$(mktemp -d /tmp/idea4201-work.XXXXXX)}
nohup caffeinate -s -i sh -c '
    set -u
    WS=$1; WORKERS=$2; WORK=$3; STAGES=$4
    PY=.venv/bin/python
    has() { case " $STAGES " in *" $1 "*) return 0;; esac; return 1; }
    if has grid; then
        echo "studio_run: grid (recovery, benign, scaling, stress, coupled) $(date)"
        $PY experiments/run_all.py --wsafety "$WS" --workers "$WORKERS" --work "$WORK" --part all || exit 1
    fi
    if has record; then
        echo "studio_run: record (A1) $(date)"
        if [ -z "${QWEN_GGUF:-}" ] || [ -z "${LLAMA_GGUF:-}" ]; then
            echo "studio_run: QWEN_GGUF / LLAMA_GGUF not set: the llama-server must be started first for each"
            echo "  model; start it by hand and run experiments/run_llm.sh as in experiments/AGENT_SESSIONS.md,"
            echo "  then STAGES=\"agents analyze\" sh experiments/studio_run.sh $WS. Stopping after the grid."
            exit 0
        fi
        SERVER=${LLAMA_SERVER:-llama-server}; PORT=${PORT:-8080}; URL=http://localhost:$PORT/v1
        for pair in "qwen2.5-7b-instruct:$QWEN_GGUF" "llama-3.1-8b-instruct:$LLAMA_GGUF"; do
            MODEL=${pair%%:*}; GGUF=${pair#*:}
            "$SERVER" -m "$GGUF" --port "$PORT" -c 16384 > "results/llama-server-$MODEL.log" 2>&1 &
            SPID=$!
            n=0
            until $PY -c "import sys,urllib.request; urllib.request.urlopen(sys.argv[1] + \"/models\", timeout=5)" "$URL" 2>/dev/null; do
                n=$((n + 1)); [ $n -le 300 ] || { echo "studio_run: $MODEL server did not answer"; kill $SPID; exit 1; }
                sleep 2
            done
            PY=$PY WSAFETY="$WS" bash experiments/run_llm.sh "$MODEL" "$URL" 16384; st=$?
            kill $SPID 2>/dev/null; wait $SPID 2>/dev/null
            [ $st = 0 ] || { echo "studio_run: recording $MODEL stopped ($st); rerun to resume"; exit 1; }
        done
        $PY experiments/record_agent_sessions.py --wsafety "$WS" --summary --out results/agent_sessions
    fi
    if has agents; then
        echo "studio_run: agents (A1 trials) $(date)"
        $PY experiments/run_all.py --wsafety "$WS" --workers "$WORKERS" --work "$WORK" --part agents || exit 1
    fi
    if has analyze; then
        echo "studio_run: analyze (completeness check) $(date)"
        $PY experiments/analyze.py --wsafety-results "$WS/results" --tables "$WORK/tables" || true
    fi
    echo "studio_run: all stages done $(date)"' sh "$WS" "${WORKERS:-16}" "$WORK" "${STAGES:-grid record agents analyze}" \
    >> results/run.log 2>&1 &
echo "started (pid $!); progress in $(pwd)/results/run.log"
