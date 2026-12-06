"""Add explicit official raw-Source routes; retain Muse's other adapters.

Inventory membership is not annotation, Static eligibility, or physical PASS.
The original per-episode freezer must still recheck all input SHA bindings.
"""
import hashlib,json,sys
from pathlib import Path

BASE=Path('/data/rpcl/rpcl_stageb_candidate_v2_20261124/runtime_candidate_v2')
sys.path.insert(0,str(BASE))
from source_adapters import AdapterError, inventory as original_inventory

BINDINGS=Path('/data/rpcl/rpcl_muse_recovery_20261123_v1/source_bindings.v1.json')

def read(path):return json.loads(Path(path).read_text())
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def inventory_bound(binding, *, limit, membership_reader, canonical_parent):
    if type(limit)is not int or not 1<=limit<=200:raise AdapterError('BOUNDED_INVENTORY_LIMIT_REQUIRED')
    task,family=binding['task'],binding['family']
    relative=binding['official_registry_path']
    if Path(relative).parts[:4] != ('v1.0','pretrain','composite',task):
        raise AdapterError('OFFICIAL_COMPOSITE_PRETRAIN_REQUIRED')
    root=Path(binding['root']).resolve(strict=True)
    proof=binding['proof']
    if sha(proof['path'])!=proof['sha256']:raise AdapterError('SOURCE_PROOF_CHANGED')
    evidence=read(proof['path']);restricted_episode=None
    if binding['proof_kind']=='official_archive':
        if (evidence.get('status')!='OFFICIAL_SOURCE_SIZE_SHA_PRETRAIN_READBACK_PASS'
                or evidence.get('task')!=task
                or evidence.get('official_registry_key')!=relative.removeprefix('v1.0/')+'/lerobot.tar'
                or evidence.get('sha256')!=binding['archive_sha256']
                or Path(evidence.get('raw_source_root','')).resolve()!=root):
            raise AdapterError('OFFICIAL_ARCHIVE_PROOF_IDENTITY_MISMATCH')
    elif binding['proof_kind']=='frozen_episode':
        source=evidence.get('source',{})
        if (evidence.get('status')!='SOURCE_PREFLIGHT_PASS' or evidence.get('task')!=task
                or(source.get('domain'),source.get('kind'))!=('pretrain','composite')
                or source.get('official_registry_path')!=relative
                or Path(source.get('root','')).resolve()!=root):
            raise AdapterError('FROZEN_SOURCE_PROOF_IDENTITY_MISMATCH')
        restricted_episode=source['episode_index']
    else:raise AdapterError('SOURCE_PROOF_KIND_NOT_SUPPORTED')
    metadata=read(root/'extras/dataset_meta.json')
    args=metadata.get('env_args',{})
    if args.get('env_name')!=task or args.get('env_kwargs',{}).get('obj_instance_split')!='pretrain':
        raise AdapterError('OFFICIAL_TASK_OR_PRETRAIN_IDENTITY_MISMATCH')
    for name,digest in binding['anchor_files'].items():
        p=(root/name).resolve(strict=True)
        if not p.is_relative_to(root)or sha(p)!=digest:raise AdapterError('SOURCE_ANCHOR_CHANGED:'+name)
    entries=[json.loads(s)for s in(root/'meta/episodes.jsonl').read_text().splitlines()if s.strip()]
    ids=[r['episode_index']for r in entries]
    if len(set(ids))!=len(ids):raise AdapterError('DUPLICATE_OFFICIAL_EPISODE')
    parents=[];unmounted=[]
    for entry in sorted(entries,key=lambda r:r['episode_index']):
        ep=entry['episode_index']
        if type(ep)is not int or ep<0:raise AdapterError('INVALID_OFFICIAL_EPISODE_ID')
        if restricted_episode is not None and ep!=restricted_episode:continue
        rel=f'data/chunk-{ep//1000:03d}/episode_{ep:06d}.parquet'
        required=[root/rel,*[root/f'extras/episode_{ep:06d}'/n for n in('states.npz','model.xml.gz','ep_meta.json')]]
        if not all(p.is_file()and p.stat().st_size>0 for p in required):unmounted.append(ep);continue
        episode_ids,frame_ids=membership_reader(root/rel)
        if (len(episode_ids)!=entry['length'] or set(episode_ids)!={ep}
                or frame_ids!=list(range(entry['length']))):
            raise AdapterError('PARQUET_OFFICIAL_EPISODE_MEMBERSHIP_MISMATCH')
        parents.append(dict(parent_source_id=canonical_parent(relative,ep),episode_index=ep,
                            episode=f'episode_{ep:06d}.parquet',source_parquet=str(root/rel),
                            official_registry_path=relative,source_frames=entry['length']))
        if len(parents)>=limit:break
    if not parents:raise AdapterError('OFFICIAL_SOURCE_HAS_NO_MOUNTED_COMPLETE_PARENT')
    return dict(family=family,task=task,source='VERIFIED_OFFICIAL_RAW_COMPOSITE_PRETRAIN',
                source_root=str(root),official_registry_path=relative,parents=parents,
                unmounted_official_episode_ids=unmounted,
                provenance_required='PER_EPISODE_FILES_ANNOTATION_PHYSICAL_GATES_STILL_REQUIRED',
                physical_pass_inferred=False,training_release_eligible=False)

def inventory(family,task,root=None,limit=20):
    if (family,task)not in {('D4','StackCans'),('D4','RestockPantry')}:
        return original_inventory(family,task,limit=limit)if root is None else original_inventory(family,task,root=root,limit=limit)
    bindings=read(BINDINGS);binding=bindings['tasks'][task]
    if binding['family']!=family:raise AdapterError('SOURCE_Q9_FAMILY_MISMATCH')
    sys.path.insert(0,'/data/rpcl/rpcl_q9_connection_recovery_20261122_v1/runtime')
    import q9_guard_v1
    owner=q9_guard_v1.owners()[task]
    pair=(owner['family'],str(owner['split']).upper())if isinstance(owner,dict)else(owner[0],str(owner[1]).upper())
    if pair!=(family,binding['split']):raise AdapterError('SOURCE_Q9_SPLIT_MISMATCH')
    sys.path.insert(0,'/data/rpcl/RPCL_D1_D4_DELIVERABLES/releases/native_cadence_v2/code')
    from rpcl_generation_v2 import official_composite_registry
    from rpcl_phase_b import parent_source_id
    actual=official_composite_registry(Path('/workspace/robocasa/robocasa/utils/dataset_registry.py'))[task]['pretrain']['human_path']
    if actual!=binding['official_registry_path']:raise AdapterError('OFFICIAL_REGISTRY_PATH_CHANGED')
    import pyarrow.parquet as pq
    def membership(p):
        table=pq.read_table(p,columns=['episode_index','frame_index'],use_threads=False)
        return table['episode_index'].to_pylist(),table['frame_index'].to_pylist()
    return inventory_bound(binding,limit=limit,membership_reader=membership,
                           canonical_parent=lambda rel,ep:parent_source_id(dict(official_registry_path=rel,episode_index=ep)))
