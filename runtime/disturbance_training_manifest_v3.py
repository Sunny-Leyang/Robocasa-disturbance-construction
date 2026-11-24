"""Versioned future training-export gate; reads evidence, never admits samples."""
import hashlib,importlib.util,json
from pathlib import Path
from disturbance_release_contract_v3 import VERSION,validate_release,validate_split_consistency
from disturbance_evidence_targets_v3 import build_targets
Q9_PATH=Path('/data/rpcl/rpcl_q9_connection_recovery_20261122_v1/runtime/q9_guard_v1.py')
Q9_SHA='0cddfd27bcd6b3e5fe2272e5e32700cbecb910bd8f363254a6ffaa8c69395874'

def original_q9(path=Q9_PATH):
    path=Path(path)
    if hashlib.sha256(path.read_bytes()).hexdigest()!=Q9_SHA:raise ValueError('Q9_GUARD_CODE_CHANGED')
    spec=importlib.util.spec_from_file_location('original_export_q9_guard',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);module.owners();return module

def check_evidence_bytes(record,root):
    p=Path(record['evidence_path']);p=p if p.is_absolute()else root/p
    if p.stat().st_size>8*1024**2:raise ValueError('SMALL_EVIDENCE_RECEIPT_REQUIRED')
    data=p.read_bytes()
    if hashlib.sha256(data).hexdigest()!=record['evidence_sha256']:raise ValueError('EVIDENCE_RECEIPT_SHA_CHANGED')
    return data

def verify_full_media(entry,release):
    from rpcl_native256_media_v1 import validate_hdf5_native_media
    path=Path(entry['full_path'])
    with path.open('rb')as stream:actual=hashlib.file_digest(stream,'sha256').hexdigest()
    if actual!=entry['full_sha256']:raise ValueError('ACTUAL_FULL_SHA_CHANGED')
    try:result=validate_hdf5_native_media(path,verify_pixels=True)
    except KeyError as error:raise ValueError('ACTUAL_NATIVE_MEDIA_PROFILE_INCOMPLETE:'+str(error))from error
    if (result['status']!='NATIVE256_MEDIA_INDEPENDENT_READBACK_PASS'or result['full_or_window']!='FULL'
        or result['frames']!=release['boundaries']['transition_count']+1):
        raise ValueError('ACTUAL_NATIVE_MEDIA_FULL_BINDING')
    return result

def guard_disturbance_manifest(manifest_path,*,approved_protocol_sha256,q9_guard_path=Q9_PATH):
    if not isinstance(approved_protocol_sha256,str)or len(approved_protocol_sha256)!=64 or any(c not in '0123456789abcdef'for c in approved_protocol_sha256):raise ValueError('APPROVED_PROTOCOL_SHA_REQUIRED')
    path=Path(manifest_path).resolve();raw=json.loads(path.read_text());entries=raw if isinstance(raw,list)else raw.get('samples',[])
    if not entries:raise ValueError('NO_DISTURBANCE_TRAINING_ENTRIES')
    q9=original_q9(q9_guard_path);identities=[];checked=[];seen=set()
    for entry in entries:
        q9.identity(entry)
        if entry['execution_id']in seen or entry['full_sha256']in seen:raise ValueError('DUPLICATE_EXPORTED_FULL')
        seen.update((entry['execution_id'],entry['full_sha256']))
        sidecar=Path(entry['disturbance_release_sidecar']);sidecar=sidecar if sidecar.is_absolute()else path.parent/sidecar
        data=sidecar.read_bytes()
        if len(data)>8*1024**2 or hashlib.sha256(data).hexdigest()!=entry['disturbance_release_sha256']:raise ValueError('RELEASE_SIDECAR_SHA_CHANGED')
        record=json.loads(data)
        if record.get('schema')!=VERSION:raise ValueError('CURRENT_RELEASE_SCHEMA_REQUIRED')
        verdict=validate_release(record)
        if not verdict['eligible']:raise ValueError('DISTURBANCE_RELEASE_BLOCKED:'+','.join(verdict['blockers']))
        identity=record['identity'];q9.identity(identity)
        for key in ('execution_id','task','family','canonical_parent','full_sha256','split'):
            if entry.get(key)!=identity.get(key):raise ValueError('MANIFEST_SIDECAR_IDENTITY_CHANGED:'+key)
        labels=record['supervision']
        if labels['approved_protocol']['sha256']!=approved_protocol_sha256:raise ValueError('TRAINING_PROTOCOL_SHA_CHANGED')
        for evidence in list(record['accounting_evidence'].values())+list(labels['temporal_evidence'].values())+[labels['physical_inconsistency']]:
            check_evidence_bytes(evidence,sidecar.parent)
        membership=json.loads(check_evidence_bytes(record['accounting_evidence']['accepted_set'],sidecar.parent))
        if (membership.get('execution_id')!=identity['execution_id']or membership.get('full_sha256')!=identity['full_sha256']
            or membership.get('formal_admission')!='DATASET_ACCEPTED'):
            raise ValueError('ACCEPTED_LEDGER_MEMBERSHIP_NOT_ESTABLISHED')
        native_readback=verify_full_media(entry,record)
        targets=build_targets(record)
        if not any(targets['pi_valid']):raise ValueError('NO_VERIFIED_PI_TARGETS')
        identities.append(identity);checked.append(dict(entry,validated_release_schema=VERSION,checked_release_sidecar=str(sidecar),target_derivative=targets,native_media_export_readback=native_readback))
    if not validate_split_consistency(identities)['release_ready']:raise ValueError('TASK_OR_PARENT_SPLIT_LEAKAGE')
    return checked

def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--manifest',required=True);parser.add_argument('--approved-protocol-sha256',required=True);parser.add_argument('--output',required=True);args=parser.parse_args()
    output=Path(args.output)
    if output.exists():raise FileExistsError('REFUSE_TO_OVERWRITE_EXPORT')
    try:rows=guard_disturbance_manifest(args.manifest,approved_protocol_sha256=args.approved_protocol_sha256)
    except (ValueError,KeyError,OSError,TypeError)as e:
        print(json.dumps(dict(status='BLOCKED',reason=str(e),training_started=False,source_full_modified=False)));return 2
    output.parent.mkdir(parents=True,exist_ok=True)
    with output.open('x')as stream:json.dump(dict(schema='RPCL_VERIFIED_TARGET_EXPORT/3',samples=rows,training_started=False),stream)
    print(json.dumps(dict(status='VERIFIED_DERIVATIVE_EXPORTED',samples=len(rows),output=str(output),training_started=False)));return 0
if __name__=='__main__':raise SystemExit(main())
