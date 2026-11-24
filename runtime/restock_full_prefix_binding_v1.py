"""Original D1 Prefix proof checks, bound to RestockBowls only."""
import hashlib,json
from pathlib import Path
def read(p):return json.loads(Path(p).read_text())
def sha(p):
 with Path(p).open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def require(v,r):
 if not v:raise ValueError(r)
def prefix_binding(case, proof_path):
    spec_file = case / 'PREFIX_PROBE_SPEC.json'
    spec, receipt = (read(spec_file), read(proof_path))
    proof = case / 'PREFIX_RESULT.json'
    require((spec['family'], spec['task'], spec['purpose']) == ('D1', 'RestockBowls', 'TRAIN_FEASIBILITY') and receipt['status'] == 'PREFIX_PASS' and (receipt['phase_started'] is True) and (sha(spec_file) == receipt['spec_sha256']) and (receipt['gpu_binding']['host_index'] == 0) and (receipt['spec'] == str(spec_file)) and all((receipt[key] == spec[key] for key in ('family', 'task', 'episode', 'event'))), 'RESTOCK_FULL_REQUIRES_PASSING_PREFIX_LEASE')
    step, = receipt['attempts']
    require(step['returncode'] == 0 and step['stop_reason'] is None and (step['receipt']['actual'] == 'PREFIX_VALIDATED') and (step['receipt']['path'] == str(proof)) and (sha(proof) == step['receipt']['sha256']), 'RESTOCK_FULL_PREFIX_RECEIPT_CHANGED')
    result = read(proof)
    raw_path = case / 'continuous_prefix/prefix_v5/prefix_receipt.json'
    raw = read(raw_path)['result']
    require(result['evidence'] == str(raw_path) and result['evidence_sha256'] == sha(raw_path) and (raw['status'] == 'PREFIX_VALIDATED') and (raw['event_transition'] == spec['event']) and (raw['injection_executed'] is False) and (raw['frames'] == spec['event'] + 1) and (0 <= raw['source_state_l2'] <= 0.09) and (raw['source_state_l2'] == result['source_state_l2']), 'RESTOCK_FULL_RAW_PREFIX_CHANGED')
    return spec
