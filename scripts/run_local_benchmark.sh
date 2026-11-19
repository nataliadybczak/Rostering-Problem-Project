#!/usr/bin/env bash
# Benchmark a local model (MLX, OpenAI-compatible server) on both cases.
#   scripts/run_local_benchmark.sh [hf-model] [port]
# Downloads the model if needed, starts mlx_lm.server, runs a smoke test and the benchmarks
# (cases $CASES, default "vrp rostering"; sets s0-s4, 3 repeats, $ATTEMPTS attempts with feedback
# (default 1), 30 samples). SMOKE=0 skips the smoke test.
set -euo pipefail
cd "$(dirname "$0")/.."
MODEL="${1:-mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit}"
PORT="${2:-8080}"
LOG=runs/local_$(echo "$MODEL" | tr '/' '-')_a${ATTEMPTS:-1}
mkdir -p runs

uv run --with mlx-lm --with huggingface_hub python -c "from huggingface_hub import snapshot_download; snapshot_download('$MODEL')"

uv run --with mlx-lm mlx_lm.server --model "$MODEL" --port "$PORT" > "$LOG.server.log" 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null || true' EXIT
for _ in $(seq 1 120); do
  curl -sf "http://localhost:$PORT/v1/models" > /dev/null && break
  sleep 5
done

COMMON=(--provider openai --model "$MODEL" --base-url "http://localhost:$PORT/v1" --attempts "${ATTEMPTS:-1}" --samples 30 --jobs 2)
if [ "${SMOKE:-1}" != 0 ]; then
  echo "== smoke test" | tee -a "$LOG.log"
  uv run python -m rostering.prompting --case vrp run R1 K4 L2 --set s3_spec "${COMMON[@]}" 2>&1 | tee -a "$LOG.log" || true
fi
for CASE in ${CASES:-vrp rostering}; do
  echo "== benchmark $CASE" | tee -a "$LOG.log"
  uv run python -m rostering.prompting --case "$CASE" benchmark --repeats 3 "${COMMON[@]}" 2>&1 | tee -a "$LOG.log"
done
