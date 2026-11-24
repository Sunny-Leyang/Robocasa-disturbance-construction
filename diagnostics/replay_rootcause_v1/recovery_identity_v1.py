"""Recover a legacy parent binding without rewriting history or granting admission."""
import hashlib,json

def fingerprint(v):
    return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def digest(value):
    return isinstance(value,str)and len(value)==64 and all(c in '0123456789abcdef'for c in value)
def recover_identity(candidate,job,pin,configuration,verified_readbacks):
    """configuration must be the pinned existing canonical implementation.

    verified_readbacks are already hash-bound retained evidence, not claimed
    current re-verifications of the historical full files. No input is mutated.
    """
    cfg=configuration(job,pin);parent=cfg['parent_source_id'];cfg_hash=fingerprint(cfg)
    if not digest(parent)or not digest(candidate['id']):raise ValueError('CANONICAL_IDENTITY_REQUIRED')
    if candidate.get('parent')not in(None,parent):raise ValueError('EXISTING_PARENT_CONFLICT')
    if(candidate['family'],candidate['task'],candidate['episode'],candidate['event'])!=(job['family'],pin['task'],job['episode'],job['event']):
        raise ValueError('CANDIDATE_SOURCE_SCOPE_CONFLICT')
    hits=[]
    for item in verified_readbacks:
        r=item['record']
        if not digest(item.get('sha256')):raise ValueError('HISTORICAL_READBACK_DIGEST_REQUIRED')
        if(r.get('status')=='INDEPENDENT_READBACK_PASS'and r.get('parent_source_id')==parent
            and r.get('configuration_sha256')==cfg_hash and r.get('source_pin',{}).get('files')==pin['files']):
            hits.append(dict(path=item['path'],sha256=item['sha256'],full_sha256=r.get('full_sha256'),scope=r.get('scope')))
    return dict(schema='RPCL_LEGACY_PARENT_RECOVERY/1',candidate_id=candidate['id'],legacy_parent=candidate.get('parent'),canonical_parent=parent,
        configuration_sha256=cfg_hash,matching_historical_fulls=hits,
        novelty='KNOWN_PRIOR_FULL_CONFIGURATION'if hits else'UNKNOWN_REQUIRES_GLOBAL_DEDUP',
        new_production_eligible=False,canonical_row_modified=False,quota_increment=0,accepted_increment=0,training_eligible=False)
