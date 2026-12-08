"""Fully check each new immutable artifact once; serialize only JSON publication."""
from pathlib import Path
import fcntl
import os
import time

from .common import atomic,read,sha,utc

FORMAT_REVISION='hybrid_layout_and_labels_v2_1'


def identity(path):
    s=Path(path).stat()
    return dict(size=s.st_size,mtime_ns=s.st_mtime_ns,ctime_ns=s.st_ctime_ns,inode=s.st_ino,device=s.st_dev)


def sequence(row,path):
    proof=path.parent/'PHYSICAL_READBACK.json'
    return dict(hdf5_path=str(path),episode_id=f"{row['task']}_{row['recipe_key'][:16]}",
        generated_disturbance_schema='evert_disturbance_hybrid_v1',family=row['family'],env_id=row['task'],
        parent_source_id=row['parent'],official_source_episode_index=row['official_source_episode_index'],
        recipe_key=row['recipe_key'],split=row['split'],physical_readback_path=str(proof),
        physical_readback_sha256=sha(proof),artifact_sha256=row['sha256'])


def bootstrap(root):
    """Already admitted manifest entries carry their prior independent checks.

    Pipeline outputs are immutable after atomic finalization. A full audit is
    available explicitly; publication does not reread their large HDF5 payloads.
    """
    ledger=root/'ADMISSION_LEDGER.json'
    if ledger.exists():return read(ledger)
    entries={}
    for split in ('train','val'):
        path=root/(split+'_manifest.json')
        if path.exists():
            for row in read(path)['sequences']:entries[row['hdf5_path']]=dict(row,admitted_by='prior_full_validation',admitted_utc=utc())
    return dict(schema=FORMAT_REVISION,entries=entries,created_utc=utc())


def publish(root,updates):
    from . import validate as checks
    root=Path(root);started=time.monotonic();checks.advance('WAITING_MANIFEST_PUBLICATION')
    with (root/'validation.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        checks.advance('PUBLISHING_MANIFEST')
        ledger=bootstrap(root)
        for path,value in updates.items():
            if value is None:ledger['entries'].pop(path,None)
            else:ledger['entries'][path]=dict(value,admitted_by=FORMAT_REVISION,admitted_utc=utc())
        owners={x['task']:x for x in read(root/'TASK_SPLIT.json')['owners']};membership={};unique={}
        for row in ledger['entries'].values():
            owner=owners[row['env_id']]
            assert (owner['family'],owner['split'])==(row['family'],row['split']),'TASK_OWNER_MISMATCH'
            previous=membership.setdefault(row['parent_source_id'],row['split']);assert previous==row['split'],'PARENT_LEAKAGE'
            unique[row['recipe_key']]=row
        selected=list(unique.values())
        atomic(root/'ADMISSION_LEDGER.json',dict(ledger,updated_utc=utc()))
        for split in ('TRAIN','VAL'):
            atomic(root/(split.lower()+'_manifest.json'),dict(schema='evert_disturbance_hybrid_v1',
                sequences=[r for r in selected if r['split']==split],validation_empty_is_not_training_ready=not any(r['split']==split for r in selected)))
        # Preserve the historical artifact diagnostics and append current small
        # receipts; no camera bytes or inherited HDF5 hashes are read here.
        old=read(root/'VALIDATION.json') if (root/'VALIDATION.json').exists() else {}
        artifacts={x['path']:x for x in old.get('artifacts',[])}
        for path in updates:
            receipt=Path(path).parent/'ADMISSION_RECEIPT.json'
            if receipt.exists():artifacts[path]=read(receipt)['result']
        inherited=read(root/'INHERITED_MANIFEST.json').get('sequences',[]) if (root/'INHERITED_MANIFEST.json').exists() else []
        report=dict(old,at_utc=utc(),mode='incremental_full_per_artifact_short_publication',
            artifacts=list(artifacts.values()),errors=[],eligible_full_samples=len(selected),
            inherited_prior_accepted=len(inherited),parent_split_leakage=False,
            batch_training_ready=bool(selected) and any(r['split']=='VAL' for r in selected),
            last_publication_seconds=time.monotonic()-started,
            validation_contract='Each newly admitted immutable HDF5 passed all RGB/state/label checks and full SHA256; previous admitted payloads are not rehashed per publication. Use validate --deep for a complete integrity audit.')
        atomic(root/'VALIDATION.json',report)
    checks.advance('COMPLETE');return report


def check_one(root,path,force=False):
    from . import validate as checks
    root=Path(root);path=Path(path).resolve();assert path.is_relative_to((root/'samples').resolve()),'ONLY_PRODUCTION_SAMPLES'
    checks.advance('WAITING_ARTIFACT_LOCK',path)
    with (path.parent/'format.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        proof_path=path.parent/'PHYSICAL_READBACK.json'
        proof=read(proof_path) if proof_path.exists() else None
        signature=dict(identity=identity(path),proof_sha256=sha(proof_path) if proof else None,format_revision=FORMAT_REVISION)
        receipt=path.parent/'ADMISSION_RECEIPT.json'
        if not force and receipt.exists() and read(receipt)['signature']==signature:
            record=read(receipt);return record['sequence']
        if proof is None:return None
        if proof['status']!='PHYSICAL_READBACK_PASS':
            job=read(path.parent/'JOB.json')
            result=dict(path=str(path),family=job['family'],task=job['task'],split=job['split'],
                training_eligible=False,independent_physical_readback=proof['status'],
                smoke_only=False,full_official_horizon=True,reason='PHYSICAL_REVIEW_REQUIRED_RGB_ADMISSION_NOT_NEEDED')
            atomic(receipt,dict(signature=signature,result=result,sequence=None,at_utc=utc()));return None
        # At most two independent HDF5 decoders. The manifest lock is NOT held.
        slot=None
        try:
            while slot is None:
                for number in range(2):
                    candidate=(root/f'format_slot_{number}.lock').open('a')
                    try:fcntl.flock(candidate,fcntl.LOCK_EX|fcntl.LOCK_NB);slot=candidate;break
                    except BlockingIOError:candidate.close()
                if slot is None:checks.advance('WAITING_FORMAT_SLOT',path);time.sleep(.5)
            started=time.monotonic();checks.advance('VALIDATING_NEW_ARTIFACT',path)
            result=checks.validate_file(path)
            assert identity(path)==signature['identity'],'ARTIFACT_CHANGED_DURING_CHECK'
            assert sha(proof_path)==signature['proof_sha256'],'PROOF_CHANGED_DURING_CHECK'
            assert result['sha256']==proof['artifact_sha256'],'ARTIFACT_HASH_MISMATCH'
            result['format_readback_seconds']=time.monotonic()-started
            selected=sequence(result,path) if result['training_eligible'] else None
            atomic(receipt,dict(signature=signature,result=result,sequence=selected,at_utc=utc()))
            return selected
        finally:
            if slot is not None:slot.close()


def validate_incremental(root,path=None,progress_path=None):
    from . import validate as checks
    root=Path(root);checks._progress_path=progress_path or root/'validation_progress'/f'incremental_{os.getpid()}.json';checks._progress_count=0
    paths=[Path(path)] if path is not None else sorted((root/'samples').glob('*/*/episode.hdf5'))
    updates={};errors=[]
    for candidate in paths:
        try:updates[str(candidate.resolve())]=check_one(root,candidate)
        except Exception as error:
            updates[str(candidate.resolve())]=None
            errors.append(dict(path=str(candidate),error=repr(error)));checks.advance('ARTIFACT_VALIDATION_ERROR',candidate)
    report=publish(root,updates)
    if errors:
        # Persist process-local failures separately; never erase another
        # validator's receipts or insert a failing artifact into the ledger.
        atomic(root/'validation_errors'/f'{os.getpid()}.json',dict(at_utc=utc(),errors=errors))
        report=dict(report,errors=errors)
    return report
