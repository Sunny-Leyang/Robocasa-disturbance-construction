"""Freeze one RestockBowls candidate via successor discovery + preparer,
then enqueue through the resident's own q9-guarded enqueue (READY_STATIC)."""
import json, sys
from pathlib import Path
sys.path.insert(0, '/data/rpcl/rpcl_task_admission_20261117_v1/code')
sys.path.insert(0, '/data/rpcl/rpcl_stageb_recovery_20261123_v1/workflow_speed_v4')
import admission_discovery as common
import admission_discovery_restock_v1 as restock
import prepare_restock_static_source_v2 as preparer

HOME = Path('/data/rpcl/rpcl_task_admission_resident_20261117_v1')
episode = int(sys.argv[1])
ctx = restock.source_context('D1', 'RestockBowls')
common.source_context = restock.source_context
common.scanner = restock.scanner
scan = common.scan(ctx, episode)
print('scan', scan['status'], len(scan.get('candidates', [])))
if scan['status'] != 'CANDIDATES_PREPARED':
    print(json.dumps({'status': 'NO_CANDIDATE', 'reason': scan.get('reason')}))
    raise SystemExit(2)
scan_dst = HOME / 'scan' / ('D1_RestockBowls_%04d_restockv1.json' % episode)
if not scan_dst.exists():
    scan_dst.write_text(json.dumps(scan))
candidate = min(scan['candidates'], key=lambda c: c['candidate_event']['frame'])
case = Path('/data/rpcl/rpcl_task_admission_20261117_v1/cases') / (
    'firsttask_restock_ep%d_e%d_sourcev2' % (episode, candidate['candidate_event']['frame']))
packet = preparer.prepare(scan_dst, candidate['proposal_fingerprint'], case)
print('prepared', packet)

from orchestrator import read
from resident_port import ResidentPort
cfg = read('/data/rpcl/rpcl_stageb_recovery_20261123_v1/workflow_speed_v5_cpu_v2/CONFIG.cpu_speed.v5.json')
port = ResidentPort(cfg, source_only=True)
port.r.enqueue(port.db, candidate['proposal_fingerprint'], 'D1', 'RestockBowls',
               episode, packet['event'], packet['parent'],
               packet['path'], packet['sha256'])
row = port.db.execute("SELECT id,status,spec FROM candidate WHERE id=?",
                      (candidate['proposal_fingerprint'],)).fetchone()
print(json.dumps({'status': 'ENQUEUED' if row else 'ENQUEUE_REJECTED_BY_Q9_GUARD',
                  'row': dict(row) if row else None}))
