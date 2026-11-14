"""Replay representative wrappers serially with read-only input mounts."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path('/data/rpcl/newest_disturbance_data')
OUTPUT = Path('/isolated')
CASES = (
    ('D1/KettleBoiling_ep000060_event0177', 'full_v5', 'prefix_code_v5', 'observe_worker.py'),
    ('D2/StoreLeftoversInBowl_ep000088_event0190', 'full_attempt_01', 'full_code_v1', 'run_full.py'),
    ('D3/SteamInMicrowave_ep000020_event0208', 'full_v1', 'prefix_code_v1', 'observe_worker.py'),
    ('D4/StackBowlsCabinet_ep000030_event0591', 'full_v12', 'taskaware_code_v12', 'observe_worker.py'),
)


def run(case, historical, code_name, entry):
    source = ROOT / case
    attempt = OUTPUT / case
    attempt.mkdir(parents=True, exist_ok=False)
    spec = json.loads((source / historical / 'job.json').read_text())
    cfg = spec['execution']
    for path, digest in cfg['runtime_files'].items():
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != digest:
            raise ValueError(f'RUNTIME_HASH_MISMATCH {path}')
    worker = Path(cfg['worker'])
    runtime = worker.parent
    code = source / code_name
    if spec['family'] == 'D2':
        # The scoped wrapper binds its marker and sibling directories to output.parent.
        for directory in (runtime, code):
            shutil.copytree(directory, attempt / directory.name,
                            ignore=shutil.ignore_patterns('__pycache__', '._*'))
        local_runtime = attempt / runtime.name
        policy = local_runtime / 'rpcl_v2_policy.json'
        cfg['runtime_files'][str(policy)] = cfg['runtime_files'][str(runtime / policy.name)]
        runtime = local_runtime
        code = attempt / code_name
    if spec['family'] == 'D4':
        # Preserve the wrapper's sibling runtime lookup. Outputs go to a separate directory.
        assert code.parent == runtime.parent
    full = attempt / 'full'
    full.mkdir()
    spec['output'] = str(full)
    spec['approved_archive'] = str(attempt / 'unpublished')
    job = full / 'job.json'
    job.write_text(json.dumps(spec))
    paths = [code, runtime, Path('/workspace/data_construction/d3_mesh_anchor_adapter_20261022'),
             Path('/workspace/data_construction'), Path('/workspace/robocasa'), Path('/workspace/robosuite')]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, paths)))
    with (attempt / 'worker.log').open('xb') as log:
        subprocess.run([sys.executable, '-B', str(code / entry), str(job), str(full)],
                       env=env, stdout=log, stderr=subprocess.STDOUT,
                       timeout=cfg['timeout_seconds'], check=True)
    # Validate the HDF5 through the frozen validator without importing simulator modules.
    subprocess.run([sys.executable, '-B', '-c',
                    'from rpcl_v2_artifacts import validated_contract; import sys; '
                    'print(validated_contract(sys.argv[1], evidence_only=True)[1])',
                    str(full / spec['source']['task'] / f"episode_{spec['episode']:06d}.hdf5")],
                   env=env, check=True)


if __name__ == '__main__':
    failed = False
    for case in CASES:
        try:
            run(*case)
            print(case[0], 'PASS', flush=True)
        except Exception as exc:
            failed = True
            print(case[0], 'FAIL', str(exc), flush=True)
    raise SystemExit(failed)
