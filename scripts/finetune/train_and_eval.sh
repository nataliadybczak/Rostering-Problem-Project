#!/usr/bin/env bash
# Leave-one-case-out LoRA fine-tune of the local model and its benchmark on the held-out case.
#   scripts/finetune/train_and_eval.sh [rostering|vrp ...]     (default: both)
# For TRAIN in the arguments: build data, train finetune/adapters/<TRAIN>, serve base + adapter
# with mlx_lm.server and run the benchmark (sets s0-s4, 3 repeats, 1 attempt) on the other case.
# SKIP_TRAIN=1 reuses existing adapters. Requests must name the model "default_model": mlx_lm.server
# applies --adapter-path only to that alias, any other model name loads the bare base model.
set -euo pipefail
cd "$(dirname "$0")/../.."
MODEL=mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit
PORT=8081
mkdir -p runs
for TRAIN in "${@:-rostering vrp}"; do
  for T in $TRAIN; do
    TEST=$([ "$T" = rostering ] && echo vrp || echo rostering)
    LOG=runs/finetune_${T}_to_${TEST}
    echo "== train on $T, test on $TEST" | tee -a "$LOG.log"
    if [ -z "${SKIP_TRAIN:-}" ]; then
      uv run python scripts/finetune/build_dataset.py --train-case "$T" | tee -a "$LOG.log"
      uv run --with mlx-lm python -m mlx_lm lora -c scripts/finetune/lora.yaml --data "finetune/data/$T" \
          --adapter-path "finetune/adapters/$T" 2>&1 | grep --line-buffered -E "iter|val|train_loss|Error|Traceback" \
          | tee -a "$LOG.log"
    fi
    uv run --with mlx-lm mlx_lm.server --model "$MODEL" --adapter-path "finetune/adapters/$T" --port "$PORT" \
        > "$LOG.server.log" 2>&1 &
    SERVER=$!
    for _ in $(seq 1 120); do curl -sf "http://localhost:$PORT/v1/models" > /dev/null && break; sleep 5; done
    uv run python -m rostering.prompting --case "$TEST" benchmark --repeats 3 --provider openai \
        --model default_model --label "Qwen3-Coder-30B-A3B-lora-$T" --base-url "http://localhost:$PORT/v1" --attempts 1 --samples 30 --jobs 2 \
        2>&1 | tee -a "$LOG.log"
    kill $SERVER 2>/dev/null || true
    wait $SERVER 2>/dev/null || true
  done
done
