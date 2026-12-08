"""Independent artifact readback, training manifests and real-frame QA exports."""
from pathlib import Path
import json
import hashlib

from .common import SCHEMA, atomic, configure_runtime_imports, read, sha, utc, recipe_key


_progress_path=None
_progress_count=0


def advance(stage,path=None):
    global _progress_count
    _progress_count+=1
    if _progress_path is not None:
        # Heartbeats are transient, unlike durable onset/proof/manifest records.
        # Atomic replacement is sufficient and avoids fsync on every RGB block.
        import os,json
        progress=Path(_progress_path);progress.parent.mkdir(parents=True,exist_ok=True)
        temp=progress.with_name(f'.{progress.name}.{os.getpid()}.tmp')
        temp.write_text(json.dumps(dict(stage=stage,frame=_progress_count,current_file=str(path) if path else None,updated_utc=utc())))
        os.replace(temp,progress)


def validate_file(path):
    import h5py
    import numpy as np
    configure_runtime_imports(['/home/keymanip'])
    from rpcl_v1.generated_disturbance_data import validate_layout
    from robocasa_lerobot_to_rpcl import build_embodied_state_26d,load_required_dependencies
    load_required_dependencies()
    path=Path(path)
    with h5py.File(path,'r') as h:
        n=validate_layout(h);meta=json.loads(h['metadata_json'][()]);onset=meta['onset']
        assert h['state'].shape==(n,16) and h['action'].shape==(n-1,12)
        assert all(np.isfinite(h[k][:]).all() for k in ('state','action','embodied_state','timestamps','simulator_state'))
        rebuilt,_=build_embodied_state_26d(h['state'][:],h['action'][:])
        assert np.allclose(rebuilt,h['embodied_state'][:],rtol=0,atol=1e-6),'26D_NOT_DERIVED_FROM_REAL_TRANSITIONS'
        labels=h['disturbance_labels'][:];valid=h['disturbance_supervision_valid'][:]
        assert labels.shape==valid.shape==(n-1,)
        assert not h['verification_supervision_valid'][:].any()
        assert np.isin(labels,[0,1]).all()
        begin=meta['first_simulated_frame'];seam=begin-1
        expected=np.ones(n-1,bool)
        if begin:expected[seam]=False
        assert np.array_equal(expected,h['provenance_transition_valid'][:])
        fused=onset['visible_fused']
        if fused:
            t=fused['transition'];assert fused['frame']==t+1 and t>=onset['injection']['transition']
            assert np.array_equal(np.flatnonzero(labels),np.arange(t,min(n-1,t+onset['positive_transitions'])))
            assert valid[labels>0].all()
        elif labels.any():raise AssertionError('UNKNOWN_ONSET_HAS_POSITIVE_LABELS')
        full=bool(meta['full_official_horizon'])
        if full:assert n==meta['source_frame_count']
        for camera in ('agent','wrist'):
            pixels=h[f'camera_suffix/{camera}/rgb_native256']
            assert pixels.dtype==np.uint8
            # Decode/read every compressed suffix chunk, not just HDF5 headers.
            for start in range(0,len(pixels),32):
                advance('FORMAT_RGB_CHUNKS',path)
                batch=pixels[start:start+32]
                assert batch.shape[1:]==(256,256,3)
                spread=float(batch.std(dtype=np.float32))
                if .99<=spread<=1.01:spread=float(batch.std())
                assert spread>1
        artifact_sha=sha(path)
        physical_path=path.parent/'PHYSICAL_READBACK.json'
        physical=read(physical_path) if physical_path.exists() else None
        physical_pass=physical is not None and physical['status']=='PHYSICAL_READBACK_PASS' and physical['artifact_sha256']==artifact_sha
        return dict(path=str(path),sha256=artifact_sha,frames=n,simulated_frames=n-begin,
                    full_official_horizon=full,smoke_only=bool(h.attrs['smoke_only']),
                    training_eligible=fused is not None and full and not bool(h.attrs['smoke_only']) and physical_pass,
                    independent_physical_readback=physical['status'] if physical else 'NOT_RUN',
                    family=meta['family'],task=meta['env_id'],split=meta['task_split'],
                    parent=meta['parent_source_id'],official_source_episode_index=meta['job']['episode'],recipe_key=recipe_key(meta['job']),onset=onset,
                    source_hdf5_scalar_arrays='PASS',camera_state_and_time_sync='PASS',
                    real_26d_reconstruction='PASS',all_suffix_rgb_chunks_read='PASS')


def validate(root,progress_path=None,hdf5=None,deep=False):
    if not deep:
        from .admission import validate_incremental
        # Existing family managers already supply the job-owned progress path.
        # Infer their candidate without stopping generation or restarting them.
        if hdf5 is None and progress_path is not None:
            candidate=Path(progress_path).parent/'episode.hdf5'
            if candidate.exists():hdf5=candidate
        return validate_incremental(root,path=hdf5,progress_path=progress_path)
    return validate_deep(root,progress_path)


def validate_deep(root,progress_path=None):
    # One publisher for the global manifests. Other families can render while
    # waiting; they cannot publish a stale snapshot over a newer manifest.
    import fcntl
    global _progress_path
    root=Path(root);_progress_path=progress_path or root/'validation_progress'/(__import__('os').getpid().__str__()+'.json')
    advance('WAITING_VALIDATION_LOCK')
    with (root/'validation.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        advance('VALIDATION_STARTED')
        report=_validate_locked(root)
        # An explicit deep audit is authoritative. A rejected entry must not
        # reappear from an older admission ledger at the next publication.
        entries={}
        for split in ('train','val'):
            for row in read(root/(split+'_manifest.json'))['sequences']:
                entries[row['hdf5_path']]=dict(row,admitted_by='explicit_deep_audit',admitted_utc=utc())
        atomic(root/'ADMISSION_LEDGER.json',dict(schema='hybrid_layout_and_labels_v2_1',entries=entries,updated_utc=utc()))
        advance('COMPLETE')
        return report


def _validate_locked(root):
    import time
    root=Path(root);results=[];errors=[]
    for section in ('smoke','samples'):
        for p in sorted((root/section).glob('*/*/episode.hdf5')):
            try:
                advance('FORMAT_FILE',p)
                # Reuse readback only when the actual file identity and physical
                # evidence are unchanged. Never repeatedly decompress old pilots.
                stamp=p.stat();proof=p.parent/'PHYSICAL_READBACK.json'
                signature=dict(size=stamp.st_size,mtime_ns=stamp.st_mtime_ns,inode=stamp.st_ino,
                    physical_sha256=sha(proof) if proof.exists() else None,validator_sha256=sha(__file__),
                    recipe_identity_sha256=sha(Path(__file__).with_name('common.py')))
                cache=p.parent/'FORMAT_READBACK.json'
                if cache.exists() and read(cache).get('signature')==signature:
                    result=read(cache)['result']
                else:
                    started=time.monotonic();result=validate_file(p)
                    result['format_readback_seconds']=time.monotonic()-started
                    atomic(cache,dict(signature=signature,result=result))
                results.append(result)
                print(json.dumps(dict(event='FORMAT_READBACK_PASS',family=result['family'],path=str(p),
                    seconds=result.get('format_readback_seconds'))),flush=True)
            except Exception as e:errors.append(dict(path=str(p),error=repr(e)))
    # Freeze train/val membership from the globally unique task owner mapping.
    owners={r['task']:r for r in read(root/'TASK_SPLIT.json')['owners']}
    memberships={};selected=[]
    for row in results:
        assert owners[row['task']]['family']==row['family'] and owners[row['task']]['split']==row['split']
        previous=memberships.setdefault(row['parent'],row['split'])
        assert previous==row['split'],'PARENT_LEAKAGE'
        if row['training_eligible'] and not row['smoke_only']:
            selected.append(dict(hdf5_path=row['path'],episode_id=f"{row['task']}_{row['recipe_key'][:16]}",
                generated_disturbance_schema=SCHEMA,family=row['family'],env_id=row['task'],
                parent_source_id=row['parent'],official_source_episode_index=row['official_source_episode_index'],recipe_key=row['recipe_key'],split=row['split']))
            selected[-1]['physical_readback_path']=str(Path(row['path']).parent/'PHYSICAL_READBACK.json')
            selected[-1]['physical_readback_sha256']=sha(selected[-1]['physical_readback_path'])
            selected[-1]['artifact_sha256']=row['sha256']
    inherited=root/'INHERITED_MANIFEST.json'
    inherited_count=0
    if inherited.exists():
        for row in read(inherited)['sequences']:
            advance('INHERITED_INTEGRITY',row['hdf5_path'])
            assert sha(row['hdf5_path'])==row['artifact_sha256'],'INHERITED_ARTIFACT_CHANGED'
            assert sha(row['physical_readback_path'])==row['physical_readback_sha256'],'INHERITED_PROOF_CHANGED'
            proof=read(row['physical_readback_path'])
            assert proof['status']=='PHYSICAL_READBACK_PASS' and proof['artifact_sha256']==row['artifact_sha256']
            assert owners[row['env_id']]['family']==row['family'] and owners[row['env_id']]['split']==row['split']
            previous=memberships.setdefault(row['parent_source_id'],row['split'])
            assert previous==row['split'],'INHERITED_PARENT_LEAKAGE'
            selected.append(row);inherited_count+=1
    latest_pilots={}
    for row in results:
        if not row['smoke_only']:continue
        result_path=Path(row['path']).parent/'RESULT.json'
        meta=read(result_path)
        visible=meta.get('onset',{}).get('visible_fused')
        if visible and visible.get('evidence',{}).get('target_local_segmentation'):
            previous=latest_pilots.get(row['family'])
            if previous is None or result_path.stat().st_mtime>Path(previous['path']).parent.joinpath('RESULT.json').stat().st_mtime:
                latest_pilots[row['family']]=row
    for split in ('TRAIN','VAL'):
        # Deduplicate identical interventions, retaining distinct parent variants.
        # All variants of each parent still share one frozen task split.
        unique={}
        for row in selected:
            old=unique.get(row['recipe_key'])
            if old is None or Path(row['hdf5_path']).stat().st_mtime > Path(old['hdf5_path']).stat().st_mtime:
                unique[row['recipe_key']]=row
        selected=list(unique.values())
        atomic(root/(split.lower()+'_manifest.json'),dict(schema=SCHEMA,sequences=[r for r in selected if r['split']==split],
            validation_empty_is_not_training_ready=not any(r['split']==split for r in selected)))
    report=dict(at_utc=utc(),inherited_prior_accepted=inherited_count,artifacts=results,errors=errors,eligible_full_samples=len(selected),
                all_four_families_tested=set(r['family'] for r in results)=={'D1','D2','D3','D4'},
                latest_strict_pilots=latest_pilots,
                parent_split_leakage=False,batch_training_ready=bool(selected) and any(r['split']=='VAL' for r in selected))
    atomic(root/'VALIDATION.json',report)
    return report


def make_qa(root):
    import h5py
    import numpy as np
    import imageio.v2 as imageio
    from PIL import Image,ImageDraw
    root=Path(root);out=root/'qa';out.mkdir(exist_ok=True)
    validation=read(root/'VALIDATION.json')
    representatives=dict(validation.get('latest_strict_pilots',{}))
    for row in validation.get('artifacts',[]):
        if row['training_eligible'] and row['family'] not in representatives:representatives[row['family']]=row
    paths=[Path(row['path']) for row in representatives.values()]
    for p in sorted(paths):
        with h5py.File(p) as h:
            meta=json.loads(h['metadata_json'][()]);begin=meta['first_simulated_frame'];event=meta['onset']['injection']['transition']
            family=meta['family'];duration=min(len(h['camera_suffix/agent/rgb_native256']),event-begin+33)
            frames=[]
            for i in range(duration):
                canvas=Image.new('RGB',(512,286),'white');draw=ImageDraw.Draw(canvas)
                source_frame=begin+i
                for col,view in enumerate(('agent','wrist')):
                    img=h[f'camera_suffix/{view}/rgb_native256'][i]
                    canvas.paste(Image.fromarray(img),(col*256,24))
                    onset=meta['onset']['visible_by_camera'][view]
                    visible=onset is not None and source_frame>=onset['frame']
                    draw.rectangle((col*256,0,(col+1)*256,23),fill='#227c46' if visible else '#696969')
                    draw.text((col*256+6,5),f"{family} {view}: {'visible' if visible else 'no confirmed onset yet'}",fill='white')
                draw.text((5,274),f'Source frame {source_frame}; injection after frame {event}; real simulation',fill='black')
                frames.append(np.asarray(canvas))
            imageio.mimsave(out/f'{family}_agent_wrist.mp4',frames,fps=20,macro_block_size=2)
            indices=[max(0,event-begin),min(duration-1,event-begin+1),min(duration-1,event-begin+8)]
            sheet=Image.new('RGB',(512*3,286),'white')
            for k,i in enumerate(indices):sheet.paste(Image.fromarray(frames[i]),(512*k,0))
            sheet.save(out/f'{family}_before_onset_after.png')
    return str(out)
