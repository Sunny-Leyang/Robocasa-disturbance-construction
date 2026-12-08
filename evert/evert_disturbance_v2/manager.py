"""Bounded task traversal for serial or isolated per-family production lanes."""
from pathlib import Path
import fcntl
import os
import subprocess
import sys
import time

from .common import DEFAULT_ROOT,atomic,read,sha,utc


def active_processes(root):
    running=[]
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit() or int(proc.name)==os.getpid():continue
        try:
            args=[x.decode() for x in (proc/'cmdline').read_bytes().split(b'\0') if x]
            if '/workspace/data_construction/evert_disturbance_pipeline_v2.py' not in args:continue
            configured=Path(args[args.index('--root')+1]) if '--root' in args else DEFAULT_ROOT
            if configured.resolve()!=Path(root).resolve():continue
            command=next((x for x in ('generate','pilot','run','resume','parallel','physical-readback') if x in args),None)
            if command:running.append(dict(pid=int(proc.name),command=command))
        except (OSError,ValueError,UnicodeError):continue
    return running


def status(root):
    root=Path(root);running=active_processes(root);records=[]
    for kind in ('smoke','samples'):
        for path in (root/kind).glob('*/*/RESULT.json'):
            record=read(path);records.append(dict(kind=kind,**record))
    validation=read(root/'VALIDATION.json') if (root/'VALIDATION.json').exists() else {}
    batch=read(root/'BATCH_STATUS.json') if (root/'BATCH_STATUS.json').exists() else {}
    progress=None
    if batch.get('mode')=='four_family_processes':
        from .parallel import family_progress
        progress={family:family_progress(root,family) for family in ('D1','D2','D3','D4')}
    elif batch.get('job'):
        folder=root/'samples'/batch['family']/batch['job']
        progress_file=folder/('READBACK_STATUS.json' if batch.get('stage')=='PHYSICAL_READBACK' else 'STATUS.json')
        if progress_file.exists():progress=read(progress_file)
    elif batch.get('task') and 'episode' in batch:
        progress_file=root/'proposals'/batch['task']/f"ep{batch['episode']:06d}_round{batch['round']:02d}"/'STATUS.json'
        if progress_file.exists():progress=read(progress_file)
    if progress and batch.get('mode')!='four_family_processes':progress={k:progress[k] for k in ('stage','status','frame','source_frames','elapsed_s','updated_utc') if k in progress}
    # A completed family can be resumed independently after new official
    # sources are installed. The original supervisor retains its old Popen;
    # report the independent lane from its own receipt and actual process.
    independent_path=root/'INDEPENDENT_D4_WORKER.json'
    if independent_path.exists() and batch.get('mode')=='four_family_processes':
        independent=read(independent_path)
        pid=independent.get('pid')
        live=any(p['pid']==pid and p['command']=='resume' for p in running)
        from .parallel import family_progress
        batch.setdefault('lanes',{})['D4']=dict(pid=pid,
            returncode=None if live else independent.get('returncode'),
            independent=True,process_running=live,**family_progress(root,'D4'))
        # The original three lanes may finish before this additional D4 lane.
        # Its supervisor then stops publishing; manifests remain authoritative.
        from collections import Counter
        sequences=[]
        for split in ('train','val'):
            manifest=root/(split+'_manifest.json')
            if manifest.exists():sequences.extend(read(manifest).get('sequences',[]))
        batch['independent_validation_eligible']=len(sequences)
        batch['task_counts']=dict(Counter(r['env_id'] for r in sequences))
        batch['family_counts']=dict(Counter(r['family'] for r in sequences))
        batch['status']='RUNNING_PARALLEL' if any(p['command']=='resume' for p in running) else 'PARALLEL_STOPPED'
    return dict(at_utc=utc(),root=str(root),active_processes=running,live_progress=progress,
        generation_running=any(p['command'] in ('generate','pilot','run','resume','parallel') for p in running),
        smoke_completed=sum(r['kind']=='smoke' and r['status']=='SMOKE_COMPLETE' for r in records),
        full_generated=sum(r['kind']=='samples' and r['status'].startswith('GENERATED') for r in records),
        independent_validation_eligible=validation.get('eligible_full_samples',0),
        batch_training_ready=validation.get('batch_training_ready',False),
        production=batch,
        failures=[{k:r.get(k) for k in ('kind','family','task','status','reason')} for r in records if r['status'] in ('REJECTED','ERROR')],
        historical_recipe_preparation=read(root/'PREPARATION.json'),
        official_parent_inventory={k:v for k,v in read(root/'PARENT_INVENTORY.json').items() if k!='tasks'} if (root/'PARENT_INVENTORY.json').exists() else None)


def run_batch(root,max_samples,max_attempts,family=None):
    """Fair task traversal, fixed Q9 ownership and finite rounds over official parents."""
    import shutil
    from .discovery import inventory
    from .watchdog import run_guarded
    from .common import append,recipe_key,register_jobs
    root=Path(root)
    with (root/(f'manager_{family}.lock' if family else 'manager.lock')).open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        import signal
        signal.signal(signal.SIGTERM,lambda signum,frame:sys.exit(143))
        # The manager owns this lock; child jobs own their family generation lock.
        if not family and active_processes(root):raise RuntimeError('Another factory task is active')
        if family:
            # All independent family lanes belong to one supervisor; prevent
            # an accidental standalone family manager racing the serial manager.
            owner=os.environ.get('EVERT_PARALLEL_OWNER')
            if not owner or not Path('/proc',owner).exists():
                raise RuntimeError('Family managers must be launched by the parallel supervisor')
        config=read(root/'CONFIG.json');catalog=read(root/'PARENT_INVENTORY.json') if family else inventory(root)
        if family and config['gpu']!=3:raise RuntimeError('Concurrent family workers must use GPU3')
        groups={family:[t for t in catalog['tasks'] if t['family']==family] for family in ('D1','D2','D3','D4')}
        # Start with parent contexts already verified in the small pilot, then
        # traverse every remaining official parent once in the same round.
        pilots=read(root/'VALIDATION.json').get('latest_strict_pilots',{}) if (root/'VALIDATION.json').exists() else {}
        preferred={}
        for pilot_family,row in pilots.items():
            job_file=Path(row['path']).parent/'JOB.json'
            if job_file.exists():
                job=read(job_file);preferred[job['task']]=job['episode']
                groups[pilot_family].sort(key=lambda t:t['task']!=job['task'])
        for task in catalog['tasks']:
            if task['task'] in preferred:task['parents'].sort(key=lambda parent:parent['episode']!=preferred[task['task']])
        tasks=[groups[f][i] for i in range(6) for f in groups if family is None or f==family]
        batch_path=root/(f'BATCH_STATUS_{family}.json' if family else 'BATCH_STATUS.json')
        attempted=accepted=0;counts={};parents={};seen=set();accepted_source=set()
        for split in ('train','val'):
            path=root/(split+'_manifest.json')
            for row in read(path).get('sequences',[]) if path.exists() else []:
                counts[row['env_id']]=counts.get(row['env_id'],0)+1
                parents[row['parent_source_id']]=parents.get(row['parent_source_id'],0)+1
                if row.get('recipe_key'):seen.add(row['recipe_key'])
                # Canonical relocation preserves historical aliases. Recompute
                # keys for these sources too: old stored keys were resolved
                # before the move and must still block the identical recipe.
                if row['env_id'] in ('DryDrinkware','PlaceFoodInBowls'):
                    saved_job=Path(row['hdf5_path']).parent/'JOB.json'
                    if saved_job.exists():seen.add(recipe_key(read(saved_job)))
                if 'official_source_episode_index' in row:
                    accepted_source.add((row['env_id'],int(row['official_source_episode_index'])))
                else:
                    job_file=Path(row['hdf5_path']).parent/'JOB.json'
                    if job_file.exists():job=read(job_file)
                    else:
                        import h5py,json
                        with h5py.File(row['hdf5_path']) as h:
                            job=json.loads(h['metadata_json'][()])['job']
                    accepted_source.add((job['task'],job['episode']))
        initial=dict(counts);script='/workspace/data_construction/evert_disturbance_pipeline_v2.py'
        queue=read(root/'QUEUE.json');known={}
        for job in queue['jobs']:
            if job.get('generation_revision')!='bounded_search_v2':continue
            # Exact historical duplicate recipes must not cause repeat generation.
            known.setdefault((job['task'],job['episode']),[]).append(job)
        for row in tasks:
            if not row['parents']:append(root/'SKIPS.jsonl',dict(stage='INVENTORY',task=row['task'],reason=row['status']))
        (root/'receipts').mkdir(exist_ok=True)
        def guarded(args,stage,log,timeout,progress):
            if args[0]=='validate' and '--progress-path' not in args:
                marker=root/'validation_progress'/f'manager_{os.getpid()}_{family}.json'
                args=[*args,'--progress-path',str(marker)];progress=[marker]
            return run_guarded([sys.executable,'-u',script,'--root',str(root),*args],
                root=root,stage=stage,log=log,timeout=timeout,progress=progress,
                stall=config['no_progress_timeout_s'])
        def publish(state,**extra):
            # Manifests, not a process-local counter, are authoritative. A
            # validator can admit an earlier completed artifact while this lane
            # is handling another parent.
            live_counts={}
            for split in ('train','val'):
                path=root/(split+'_manifest.json')
                for row in read(path).get('sequences',[]) if path.exists() else []:
                    task=row['env_id'];live_counts[task]=live_counts.get(task,0)+1
                    if row.get('recipe_key'):seen.add(row['recipe_key'])
                    if 'official_source_episode_index' in row:accepted_source.add((task,row['official_source_episode_index']))
            counts.clear();counts.update(live_counts)
            atomic(batch_path,dict(status=state,worker_family=family,accepted_this_run=accepted,
                attempted_this_run=attempted,task_counts={t['task']:counts.get(t['task'],0) for t in tasks},initial_task_counts=initial,
                target_per_task=config['target_per_task'],available_tasks=catalog['available_tasks'],
                updated_utc=utc(),**extra))
        # Finish independent proof for complete artifacts left by an interrupted
        # readback; an existing final HDF5 is never regenerated or overwritten.
        recovered=False
        for path in sorted((root/'samples').glob((family or '*')+'/*/episode.hdf5')):
            if not (path.parent/'PHYSICAL_READBACK.json').exists():
                publish('RECOVERING_PHYSICAL_READBACK',path=str(path))
                guarded(['physical-readback','--hdf5',str(path)],'RECOVERY_READBACK',
                    root/'logs'/('recover_'+path.parent.name+'.log'),config['readback_timeout_s'],[path.parent/'READBACK_STATUS.json'])
                recovered=True
        if recovered:
            guarded(['validate'],'RECOVERY_FORMAT',root/'logs'/'recovery_validation.log',config['validation_timeout_s'],[])
            counts.clear();parents.clear();seen.clear();accepted_source.clear()
            for split in ('train','val'):
                path=root/(split+'_manifest.json')
                for row in read(path).get('sequences',[]) if path.exists() else []:
                    counts[row['env_id']]=counts.get(row['env_id'],0)+1
                    parents[row['parent_source_id']]=parents.get(row['parent_source_id'],0)+1
                    seen.add(row['recipe_key'])
                    job=read(Path(row['hdf5_path']).parent/'JOB.json')
                    accepted_source.add((job['task'],job['episode']))
            initial=dict(counts)
        # Each candidate revision has its own receipts under the independent V2 root.
        # Interleave tasks at each parent index so one hard task cannot starve others.
        for round_index in range(1,config.get('max_parent_rounds',20)+1):
            for parent_index in range(max(len(t['parents']) for t in tasks)):
                for task in tasks:
                    if accepted>=max_samples or attempted>=max_attempts:
                        publish('BOUNDED_RUN_COMPLETE');return read(batch_path)
                    if shutil.disk_usage(root).free<config['reserve_gib']*1024**3:
                        publish('STOPPED_LOW_DISK_SPACE');return read(batch_path)
                    if (root/'STOP_AFTER_CURRENT').exists():
                        publish('STOPPED_BY_OPERATOR');return read(batch_path)
                    name=task['task']
                    if counts.get(name,0)>=config['target_per_task'] or parent_index>=len(task['parents']):continue
                    episode=task['parents'][parent_index]['episode']
                    receipt=root/'receipts'/f'{name}_ep{episode:06d}_round{round_index:02d}.json'
                    if receipt.exists():continue
                    publish('RUNNING',task=name,family=task['family'],episode=episode,round=round_index,stage='SELECT_PARENT')
                    outcome=dict(task=name,family=task['family'],episode=episode,round=round_index,at_utc=utc())
                    # First round permits one accepted sample per official parent,
                    # including parents already accepted during validation pilots.
                    candidates=known.get((name,episode),[]) if round_index==1 else []
                    already=(name,episode) in accepted_source
                    candidates=[j for j in candidates if not (root/'samples'/j['family']/j['id']/'RESULT.json').exists()]
                    if round_index==1 and already:
                        atomic(receipt,dict(outcome,status='PARENT_ALREADY_ACCEPTED'));continue
                    proposal=root/'proposals'/name/f'ep{episode:06d}_round{round_index:02d}'
                    if not candidates:
                        attempted+=1
                        result=guarded(['discover','--task',name,'--episode',str(episode),'--round',str(round_index)],
                            'DISCOVERY',root/'logs'/f'discover_{name}_{episode}_{round_index}.log',
                            config['discovery_timeout_s'],[proposal/'STATUS.json'])
                        if result['returncode'] or not (proposal/'PROPOSAL.json').exists():
                            atomic(receipt,dict(outcome,status='DISCOVERY_FAILED',process=result));continue
                        proposed=read(proposal/'PROPOSAL.json');candidates=proposed['jobs']
                        if not candidates:
                            atomic(receipt,dict(outcome,status='NO_ADMISSIBLE_PROPOSAL',details=proposed))
                            append(root/'SKIPS.jsonl',dict(outcome,reason='NO_ADMISSIBLE_PROPOSAL',details=proposed.get('rejected',[])))
                            continue
                        queue=register_jobs(root,candidates)
                    else:attempted+=1
                    # One selected, grounded intervention per parent in a round.
                    def candidate_priority(j):
                        pilot=root/'smoke'/j['family']/j['id']/'RESULT.json'
                        okay=False;mtime=0
                        if pilot.exists():
                            record=read(pilot);visible=record.get('onset',{}).get('visible_fused')
                            okay=record.get('status')=='SMOKE_COMPLETE' and bool(visible and visible.get('evidence',{}).get('target_local_segmentation'))
                            mtime=pilot.stat().st_mtime
                        return (not okay,not bool(j.get('native_contact')),-mtime,j['id'])
                    candidates.sort(key=candidate_priority)
                    accepted_parent=False;trials=[]
                    for job in candidates:
                        key=recipe_key(job);dest=root/'samples'/job['family']/job['id']
                        if key in seen:continue
                        if (dest/'RESULT.json').exists():continue
                        log=root/'logs'/('full_'+job['id']+'.log')
                        publish('RUNNING',task=name,family=job['family'],episode=episode,round=round_index,job=job['id'],stage='GENERATE')
                        result=guarded(['generate','--job',job['id']],'GENERATION',log,
                            config['generation_timeout_s'],[dest/'STATUS.json'])
                        trials.append(result)
                        if result['returncode'] or not (dest/'episode.hdf5').exists():
                            # Record semantic rejection as well as process failures.
                            details=read(dest/'RESULT.json') if (dest/'RESULT.json').exists() else result
                            append(root/'SKIPS.jsonl',dict(outcome,job=job['id'],reason='GENERATION_NOT_ACCEPTED',details=details))
                            break
                        publish('RUNNING',task=name,family=job['family'],episode=episode,round=round_index,job=job['id'],stage='PHYSICAL_READBACK')
                        result=guarded(['physical-readback','--hdf5',str(dest/'episode.hdf5')],
                            'PHYSICAL_READBACK',log,config['readback_timeout_s'],[dest/'READBACK_STATUS.json'])
                        trials.append(result)
                        if result['returncode']:break
                        # Validation has its own watchdog; no growing unbounded
                        # in-process decompression can freeze the manager.
                        result=guarded(['validate','--hdf5',str(dest/'episode.hdf5'),'--progress-path',str(dest/'FORMAT_STATUS.json')],'FORMAT_VALIDATION',log,config['validation_timeout_s'],[dest/'FORMAT_STATUS.json'])
                        trials.append(result)
                        manifest=root/(job['split'].lower()+'_manifest.json')
                        selected=read(manifest).get('sequences',[]) if manifest.exists() else []
                        if any(r.get('recipe_key')==key for r in selected):
                            accepted+=1;counts[name]=counts.get(name,0)+1
                            parents[job['parent']]=parents.get(job['parent'],0)+1;seen.add(key)
                            accepted_parent=True;accepted_source.add((name,episode))
                        else:append(root/'SKIPS.jsonl',dict(outcome,job=job['id'],reason='PHYSICAL_OR_FORMAT_REVIEW_REQUIRED'))
                        break
                    atomic(receipt,dict(outcome,status='ACCEPTED' if accepted_parent else 'SKIPPED',trials=trials))
                    publish('RUNNING',last_parent=outcome,last_parent_accepted=accepted_parent)
                if all(counts.get(t['task'],0)>=config['target_per_task'] for t in tasks if t['parents']):
                    publish('AVAILABLE_TASK_QUOTAS_REACHED',missing_tasks=[t['task'] for t in tasks if not t['parents']])
                    return read(batch_path)
        publish('PARENT_ROUNDS_EXHAUSTED',note='No fabricated completion; inspect SKIPS and missing assets')
        return read(batch_path)
