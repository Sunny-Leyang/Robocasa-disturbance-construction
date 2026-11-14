"""Package a completed single test for independent QA, without approving it."""
import json
from pathlib import Path

import h5py

from rpcl_generation_v2 import sha256
from rpcl_pi import validate
from rpcl_runtime_evidence import write_json
from rpcl_v2_artifacts import extract_window, metadata


def prepare_review(full_path, output_directory):
    full = Path(full_path).resolve()
    telemetry = full.with_suffix('.telemetry.json')
    journal = full.with_suffix('.telemetry.jsonl')
    sidecar = full.with_suffix('.pi.json')
    pi = json.loads(sidecar.read_text())
    trace = json.loads(telemetry.read_text())
    full_hash = sha256(full)
    if pi['full_sha256'] != full_hash or pi['telemetry_sha256'] != sha256(telemetry):
        raise ValueError('REVIEW_ARTIFACT_BINDING')
    with h5py.File(full, 'r') as source:
        frames = len(source['rgb'])
        md = metadata(source)
    validate(pi, frames)
    if len(trace['samples']) != frames:
        raise ValueError('REVIEW_TELEMETRY_ALIGNMENT')
    directory = Path(output_directory)
    directory.mkdir(exist_ok=False)
    window = directory / 'window.hdf5'
    mapping = extract_window(full, window, evidence_only=True)
    paths = {'full.hdf5': full, 'window.hdf5': window, 'telemetry.json': telemetry,
             'pi.json': sidecar, 'execution_journal': journal}
    package = {'schema_version': 'rpcl-review-package/1.0', 'status': 'PENDING_INDEPENDENT_QA',
               'execution_id': md['generation_protocol_v2']['execution_id'],
               'family': md['generation_protocol_v2']['plan']['family'],
               'event_transition': mapping['source_event_transition'],
               'artifacts': {name: {'path': str(path.resolve()), 'sha256': sha256(path)}
                             for name, path in paths.items()}}
    write_json(directory / 'review_manifest.json', package)
    return package
