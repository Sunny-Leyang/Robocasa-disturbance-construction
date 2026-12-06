"""Strict training release; no promotion from engineering PASS or legacy masks."""
import copy,hashlib,json
from pathlib import Path
import disturbance_release_contract_v1 as prior
VERSION='disturbance-release-contract/3'
inspect_hdf5=prior.inspect_hdf5
validate_split_consistency=prior.validate_split_consistency

def bound_evidence(record,identity,status):
    digest=record.get('evidence_sha256')
    return (isinstance(identity.get('execution_id'),str)and bool(identity['execution_id'])
            and isinstance(identity.get('full_sha256'),str)and len(identity['full_sha256'])==64
            and all(c in '0123456789abcdef'for c in identity['full_sha256'])
            and record.get('status')==status and bool(record.get('evidence_path'))
            and isinstance(digest,str)and len(digest)==64 and all(c in '0123456789abcdef'for c in digest)
            and record.get('execution_id')==identity.get('execution_id')
            and record.get('full_sha256')==identity.get('full_sha256'))

def read_pinned_receipt(record):
    path=Path(record['evidence_path'])
    if not path.is_absolute()or path.stat().st_size>8*1024**2:raise ValueError('SMALL_ABSOLUTE_RECEIPT_REQUIRED')
    data=path.read_bytes()
    if hashlib.sha256(data).hexdigest()!=record['evidence_sha256']:raise ValueError('EVIDENCE_RECEIPT_SHA_CHANGED')
    return data

def positive_interval(manifest):
    labels=manifest.get('supervision',{});events=labels.get('temporal_evidence',{});protocol=labels.get('approved_protocol',{})
    start=events.get('first_visible_transition',{}).get('transition');end=events.get('positive_end_transition',{}).get('transition')
    if type(start)is not int or type(end)is not int:raise ValueError('VISIBLE_INTERVAL_UNKNOWN')
    convention=protocol.get('positive_end_convention')
    if convention=='inclusive':end+=1
    elif convention!='exclusive':raise ValueError('POSITIVE_END_CONVENTION_UNKNOWN')
    span=(manifest.get('boundaries')or{}).get('event_subtask')or{}
    a,b=span.get('start'),span.get('end_exclusive')
    if (type(a)is not int or type(b)is not int or span.get('stage')not in {'pick','place'}
            or not a<=start<end<b):
        raise ValueError('VISIBLE_POSITIVE_INTERVAL_CROSSES_ORIGIN_SUBTASK')
    # [start,end) transitions consume frames start through end inclusive.
    return start,end

def validate_release(manifest):
    result=prior.validate_release(manifest);blockers=list(result['blockers']);identity=manifest.get('identity',{})
    records=manifest.get('accounting_evidence',{})
    for key,status in (('successful_injection','VERIFIED_SUCCESS'),('source_fidelity','PASS'),('accepted_set','MEMBER')):
        record=records.get(key,{})
        if not bound_evidence(record,identity,status):blockers.append('INDEPENDENT_'+key.upper()+'_EVIDENCE_REQUIRED')
        else:
            try:
                data=read_pinned_receipt(record)
                if key=='accepted_set':
                    membership=json.loads(data)
                    if (membership.get('execution_id')!=identity.get('execution_id')or membership.get('full_sha256')!=identity.get('full_sha256')or membership.get('formal_admission')!='DATASET_ACCEPTED'):
                        raise ValueError('ACCEPTED_LEDGER_MEMBERSHIP_NOT_ESTABLISHED')
            except (OSError,ValueError,KeyError,TypeError)as error:blockers.append(key.upper()+':'+str(error))
    labels=manifest.get('supervision',{});pi=labels.get('physical_inconsistency',{})
    if type(pi.get('value'))is not bool or not bound_evidence(pi,identity,'VERIFIED'):
        blockers.append('PI_LABEL_UNKNOWN_OR_UNBOUND')
    for key,record in labels.get('temporal_evidence',{}).items():
        if key in ('injection_transition','first_visible_transition','positive_end_transition')and not bound_evidence(record,identity,'VERIFIED'):
            blockers.append('TEMPORAL_FULL_BINDING:'+key)
    try:positive_interval(manifest)
    except ValueError as e:blockers.append(str(e))
    native=manifest.get('native_media',{})
    if (native.get('status')!='NATIVE256_MEDIA_INDEPENDENT_READBACK_PASS'
        or native.get('full_or_window')!='FULL'
        or any(native.get(k)is not True for k in ('native256','canonical368x640','source_action_clock_camera_aligned','exact_canonical_pixels_checked'))):
        blockers.append('NATIVE256_CONTENT_GEOMETRY_READBACK_REQUIRED')
    return dict(result,eligible=not blockers,blockers=blockers)

def build_sidecar(inspection,execution_identity,approved_supervision=None):
    result=prior.build_sidecar(inspection,execution_identity,approved_supervision)
    result['schema']=VERSION
    result['accounting_evidence']=copy.deepcopy(execution_identity.get('accounting_evidence',{}))
    result['release_validation']=validate_release(result)
    # Membership is only reported from its own record, never from eligibility.
    result['accepted_sets']['training_accepted']=not any('ACCEPTED_SET'in x for x in result['release_validation']['blockers'])
    return result
