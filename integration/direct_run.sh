#!/bin/bash
set -euo pipefail
repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
: "${RUN_ROOT:=/isolated}"
: "${FROZEN_ROOT:=/data/rpcl/newest_disturbance_data}"
: "${WRAPPER_HASHES:?Provide verified wrapper SHA-256 JSON}"
: "${MODEL_INPUT:=/model-input}"
: "${ROBOCASA_SOURCE:=/workspace/robocasa}"
: "${ROBOSUITE_SOURCE:=/workspace/robosuite}"
: "${RPCL_SUPPORT_DIR:=/workspace/data_construction}"
: "${MESH_MODULE_DIR:=$RPCL_SUPPORT_DIR/d3_mesh_anchor_adapter_20261022}"
python -B "$repo/integration/validate_environment.py"
if [[ ${RPCL_RESUME:-0} != 1 ]]; then
  cp -rs --no-preserve=mode "$MODEL_INPUT/." "$ROBOCASA_SOURCE/robocasa/models/"
  python -B "$repo/integration/prepare_queue.py" \
    --frozen-root "$FROZEN_ROOT" --ledger "$RUN_ROOT/ledger" \
    --output "$RUN_ROOT/jobs" --wrapper-hashes "$WRAPPER_HASHES" \
    --python-path "$MESH_MODULE_DIR" --python-path "$RPCL_SUPPORT_DIR" \
    --python-path "$ROBOCASA_SOURCE" --python-path "$ROBOSUITE_SOURCE"
fi
exec rpcl-run queue --ledger "$RUN_ROOT/ledger" \
  --trusted-contracts "$RUN_ROOT/jobs/trusted.json" \
  --launchers "$RUN_ROOT/jobs/launchers.json" "$RUN_ROOT/jobs"/{D1,D2,D3,D4}.json
