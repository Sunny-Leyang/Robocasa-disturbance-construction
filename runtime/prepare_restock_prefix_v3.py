"""Materialize original D1 Prefix from an independently verified GPU0 Static pass."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys

ROOT = Path('/data/rpcl/newest_disturbance_data/resident_v1')
CASE_ROOT = Path('/data/rpcl/rpcl_task_admission_20261117_v1/cases')
ROLES = ROOT / 'multitask_execution_round_v1/d1'
SCOPE = ROOT / 'pretrain24_production_scope_v11.json'
sys.path[:0] = [str(ROOT / p) for p in (
    'code_progressive_2400_v1_1','code_pretrain24_production_v14','code','code_v2',
    'code_gpu_v1','code_recovery_refill_v1_3')] + [str(ROLES)]
from common import sha, read

TASK = 'RestockBowls'
ROLE_SHA = '6a3c617891455167faed1f61ec379612fc693cb4082a388fec112afcaf665c22'


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def emit(path, value):
    with path.open('x') as f:
        json.dump(value, f, indent=2, allow_nan=False)
        f.write('\n')


def check_case(case):
    result = Path(case).resolve(strict=True)
    require(result.parent == CASE_ROOT.resolve(strict=True), 'RESTOCK_PREFIX_CASE_OUTSIDE_ISOLATION')
    return result


def bind_static(case, lease_path):
    spec_path = case / 'STATIC_PROBE_SPEC.json'
    spec = read(spec_path)
    require((spec['schema'], spec['purpose'], spec['family'], spec['task']) ==
            ('rpcl-train-feasibility-stage-request/1','TRAIN_FEASIBILITY','D1',TASK), 'RESTOCK_WRONG_STATIC_SPEC')
    lease = read(lease_path)
    require(lease['spec_sha256'] == sha(spec_path) and lease['gpu_binding']['host_index'] == 0
            and lease['status'] in ('STATIC_PASS','TRAIN_FEASIBILITY_STAGES_PASS'),
            'RESTOCK_GPU0_STATIC_LEASE_NOT_PASSED')
    phase, = lease['attempts']
    receipt = phase['receipt']
    result = case / 'static/result.json'
    candidate_path = case / f"D1_ep{spec['episode']}.json"
    require((phase['phase'],phase['returncode'],phase['stop_reason']) == ('static',0,None)
            and receipt['expected'] == receipt['actual'] == 'PASS_STATIC_ONLY'
            and Path(receipt['path']).resolve(strict=True) == result and receipt['sha256'] == sha(result),
            'RESTOCK_STATIC_WORKER_RECEIPT_NOT_PASSED')
    for relative, fingerprint in spec['file_sha256'].items():
        path = (case / relative).resolve(strict=True)
        require(path.is_relative_to(case) and sha(path) == fingerprint, 'RESTOCK_STATIC_INPUT_HASH_CHANGED')
    candidate = read(candidate_path)
    r = read(result)
    require(r['event']==spec['event']==candidate['candidate_event']['frame']and r.get('original_candidate_event_preserved')is True, 'RESTOCK_FROZEN_STATIC_EVENT_CHANGED')
    require(r['original_candidate_sha256'] == sha(candidate_path) == spec['file_sha256'][candidate_path.name]
            and r['source_pin_draft'] == candidate['source_pin_draft']
            and (candidate['source_episode'], candidate['task_name'], candidate['disturbance_type']) ==
                (spec['episode'],TASK,'D1')
            and r['original_mesh_geometry'] == 'PASS' and r['visibility_screen_pass'] is True
            and r['status'] == 'PASS_STATIC_ONLY' and not any(r['time_integration_calls'].values()),
            'RESTOCK_ORIGINAL_STATIC_MESH_OR_VISIBILITY_NOT_PASSED')
    manifest = result.parent / 'SHA256.json'
    manifest_rows = read(manifest)
    require({'result.json','source_native_contact_certificate.json'} <= manifest_rows.keys(),
            'RESTOCK_STATIC_MANIFEST_INCOMPLETE')
    for relative, fingerprint in manifest_rows.items():
        path = (result.parent / relative).resolve(strict=True)
        require(path.is_relative_to(result.parent) and sha(path) == fingerprint,
                'RESTOCK_STATIC_ARTIFACT_CHANGED')
    return candidate_path, candidate, result, r, spec


def prepare(case, lease_path):
    import adapters
    import pretrain24_roles
    from restock_prefix_role_v3 import bind_evidence,patch_runtime_role
    from history import History
    from refill import prior_rejection, historical_rejections

    require(sha(Path(__file__).with_name('restock_prefix_role_v3.py')) == ROLE_SHA, 'RESTOCK_ORIGINAL_ROLE_ADAPTER_CHANGED')
    candidate_path, candidate, evidence, r, spec = bind_static(case, lease_path)
    ep, e = candidate['source_episode'], int(r['event'])
    actual = dict(candidate, candidate_event=dict(candidate['candidate_event'], frame=e, plan=r['plan']))
    history = History()
    history.update(read(ROOT / 'production_index.json')['samples'])
    reason = history.reject(actual) or prior_rejection(actual, historical_rejections())
    require(not reason, reason)
    anchored_hash = sha(lease_path)
    item = dict(candidate=str(candidate_path), candidate_sha256=sha(candidate_path),
                evidence=str(evidence.parent), result_sha256=sha(evidence),
                static_ancestor=f'TRAIN_FEASIBILITY_D1_LOAD_RESTOCK_EP{ep}')
    def is_attested(passed_item, _unused_path):
        return passed_item == item and sha(lease_path) == anchored_hash
    mapping = bind_evidence(item, candidate, r, SCOPE, sha, read, is_attested, ROOT)
    camera = r.get('selected_official_camera') or 'robot0_agentview_right'
    require(camera == 'robot0_agentview_right', 'RESTOCK_PREFIX_CAMERA_OUTSIDE_ROLE')
    base = case / 'continuous_prefix'
    base.mkdir()
    batch = base / 'stage_batch'
    stage_code = batch / 'code'
    stage_code.mkdir(parents=True)
    for path in (candidate_path,case / 'STATIC_POLICY.json'):
        shutil.copyfile(path, stage_code / path.name)
    control = batch / f'control/D1_ep{ep}'
    control.mkdir(parents=True)
    emit(control / 'supervision.json', dict(static_pass=True, result_sha256=sha(evidence),
                                            source_probe_receipt_sha256=anchored_hash,
                                            purpose='TRAIN_FEASIBILITY'))
    code, final = adapters.d1(base, candidate, batch, evidence.parent, e)
    patch_runtime_role(pretrain24_roles._before_dishwasher_d1_patch,code,final,mapping)
    launcher = code / 'run_prefix.py'
    text = launcher.read_text()
    old = f"BASE=Path('/data/rpcl/newest_disturbance_data/D1/{TASK}_ep{ep:06d}_event{e:04d}')"
    require(text.count(old) == 1 and text.count("EVID=STATIC/'result'") == 1,
            'RESTOCK_ORIGINAL_PREFIX_ISOLATION_ANCHOR_CHANGED')
    text = text.replace(old, f'BASE=Path({str(base)!r})', 1)
    text = text.replace("EVID=STATIC/'result'", f'EVID=Path({str(evidence.parent)!r})', 1)
    compile(text, str(launcher), 'exec')
    launcher.write_text(text)
    verify = ROOT / 'code/prefix/verify_source.py'
    env = dict(os.environ, PYTHONPATH='/workspace/robosuite:/workspace/robocasa:/workspace/data_construction')
    with (code / 'official_source_media_validation.json').open('xb') as fd:
        subprocess.run([sys.executable,'-B',str(verify),str(candidate_path),'--camera',camera],
                       env=env, timeout=60, check=True, stdout=fd)
    lease_copy = case / 'STATIC_LEASE_ANCHOR.json'
    with lease_copy.open('xb') as fd:
        fd.write(lease_path.read_bytes())
    require(sha(lease_copy) == anchored_hash, 'RESTOCK_STATIC_LEASE_CHANGED_DURING_PREP')
    runner = case / Path(__file__).name
    with runner.open('xb') as fd:
        fd.write(Path(__file__).read_bytes())
    role_copy=case/'restock_prefix_role_v3.py'
    with role_copy.open('xb')as fd:fd.write(Path(__file__).with_name('restock_prefix_role_v3.py').read_bytes())
    frozen = {p:sha(case/p) for p in spec['file_sha256']}
    frozen[role_copy.name]=sha(role_copy)
    for path in [lease_copy, runner, case/'STATIC_PROBE_SPEC.json',
                 *evidence.parent.rglob('*'), *base.rglob('*')]:
        if path.is_file():
            frozen[str(path.relative_to(case))] = sha(path)
    result = case / 'PREFIX_PROBE_SPEC.json'
    emit(result, dict(spec, event=e, discovery_event=spec['event'], file_sha256=frozen,
                      canonical_event=e, source_media_camera=camera, anchor_static_lease_sha256=anchored_hash,
                      phases=[dict(phase='prefix', script=runner.name, args=['--run'],
                                   receipt='PREFIX_RESULT.json', pass_status='PREFIX_VALIDATED', wall_s=420)]))
    return dict(status='ISOLATED_PREFIX_PACKAGE_PREPARED', path=str(result),
                spec_sha256=sha(result), canonical_event=e)


def run(case):
    from run_d1_composite_guarded import acquire_locks, active_simulations
    import run_d1_composite_guarded as guarded
    import psutil

    spec_path = case / 'PREFIX_PROBE_SPEC.json'
    spec = read(spec_path)
    parent = int(os.environ['RPCL_VAL_LEASE_PID'])
    lease_file = Path(os.environ['RPCL_VAL_LEASE_REPORT']).resolve(strict=True)
    lease = read(lease_file)
    require(lease['spec_sha256'] == sha(spec_path) and lease['gpu_binding']['host_index'] == 0
            and psutil.Process(os.getpid()).ppid() == parent, 'RESTOCK_PREFIX_GPU0_LEASE_INVALID')
    files = tuple(int(fd) for fd in os.environ['RPCL_VAL_LOCK_FDS'].split(','))
    require(bool(files) and len(set(files)) == len(files)
            and all(os.path.samestat(os.fstat(fd), os.stat(f'/proc/{parent}/fd/{fd}')) for fd in files),
            'RESTOCK_PREFIX_LOCK_INHERITANCE_INVALID')
    locks = tuple(guarded.LOCKS) if hasattr(guarded, 'LOCKS') else ()
    if locks:
        require({Path(os.readlink(f'/proc/self/fd/{fd}')) for fd in files} == {Path(p) for p in locks},
                'RESTOCK_PREFIX_NATIVE_LOCKS_NOT_HELD')
    marker = read(ROOT / 'PAUSE')
    require(marker['lease_pid'] == parent and marker['spec_sha256'] == sha(spec_path)
            and not active_simulations(), 'RESTOCK_PREFIX_PRODUCTION_OWNERSHIP_INVALID')
    for fd in files:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    guarded.acquire_locks = lambda: [os.fdopen(os.dup(fd),'r') for fd in files]
    try:
        runpy.run_path(str(case/'continuous_prefix/prefix_code_v5/run_prefix.py'),run_name='__main__')
    finally:
        guarded.acquire_locks = acquire_locks
    out = case/'continuous_prefix/prefix_v5/prefix_receipt.json'
    result = read(out)['result']
    require(result['status'] == 'PREFIX_VALIDATED' and result['source_state_l2'] <= .09
            and not result['injection_executed'], 'RESTOCK_ORIGINAL_PREFIX_NOT_PASSED')
    emit(case/'PREFIX_RESULT.json', dict(status='PREFIX_VALIDATED', canonical_event=spec['canonical_event'],
         source_state_l2=result['source_state_l2'], evidence=str(out), evidence_sha256=sha(out),
         purpose='TRAIN_FEASIBILITY'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    flags = parser.add_mutually_exclusive_group(required=True)
    flags.add_argument('--prepare', nargs=2, metavar=('CASE','LEASE_RECEIPT'))
    flags.add_argument('--run', action='store_true')
    opts = parser.parse_args()
    if opts.prepare:
        print(json.dumps(prepare(check_case(opts.prepare[0]),Path(opts.prepare[1]).resolve(strict=True)), allow_nan=False))
    else:
        run(check_case(Path(__file__).resolve().parent))
