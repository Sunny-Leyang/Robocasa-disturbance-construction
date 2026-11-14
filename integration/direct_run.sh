#!/bin/bash
set -euo pipefail
cd /isolated
cp -rs --no-preserve=mode /model-input/. /workspace/robocasa/robocasa/models/
python -B - <<'PY'
import hashlib
import json
from pathlib import Path
import sys
sys.path.insert(0, 'integration')
from replay_frozen import CASES, ROOT
hashes = {case.split('/')[0]: hashlib.sha256((ROOT / case / directory / script).read_bytes()).hexdigest()
          for case, _, directory, script in CASES}
Path('wrapper-hashes.json').write_text(json.dumps(hashes))
PY
python -B integration/prepare_queue.py --frozen-root /data/rpcl/newest_disturbance_data --ledger /isolated/ledger --output /isolated/jobs --wrapper-hashes wrapper-hashes.json --python-path /workspace/data_construction/d3_mesh_anchor_adapter_20261022 --python-path /workspace/data_construction --python-path /workspace/robocasa --python-path /workspace/robosuite
python -B -m rpcl_run queue --ledger /isolated/ledger --trusted-contracts jobs/trusted.json --launchers jobs/launchers.json jobs/{D1,D2,D3,D4}.json
