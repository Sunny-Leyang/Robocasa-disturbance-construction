"""Four process-isolated family lanes, with one owner and atomic publication."""
from pathlib import Path
import collections
import fcntl
import os
import signal
import subprocess
import sys
import time

from .common import atomic,read,utc

FAMILIES=('D1','D2','D3','D4')


def family_progress(root,family):
    path=Path(root)/f'BATCH_STATUS_{family}.json'
    if not path.exists():return {}
    row=read(path);progress=None
    if row.get('job'):
        folder=Path(root)/'samples'/family/row['job']
        path=folder/('READBACK_STATUS.json' if row.get('stage')=='PHYSICAL_READBACK' else 'STATUS.json')
        format_paths=[p for p in (folder/'FORMAT_STATUS.json',folder/'FORMAT_RECOVERY_STATUS.json') if p.exists()]
        if format_paths and row.get('stage') in ('PHYSICAL_READBACK','FORMAT_VALIDATION'):
            latest=max(format_paths,key=lambda p:p.stat().st_mtime_ns)
            if not path.exists() or latest.stat().st_mtime_ns>=path.stat().st_mtime_ns:
                path=latest;row['effective_stage']='FORMAT_VALIDATION'
    elif row.get('task') and 'episode' in row:
        path=Path(root)/'proposals'/row['task']/f"ep{row['episode']:06d}_round{row['round']:02d}"/'STATUS.json'
    if path.exists():
        v=read(path);progress={k:v[k] for k in ('stage','status','frame','source_frames','elapsed_s','updated_utc') if k in v}
    return dict(row,live_progress=progress)


def summarize(root,processes):
    root=Path(root);rows=[]
    for split in ('train','val'):
        path=root/(split+'_manifest.json')
        if path.exists():rows+=read(path)['sequences']
    by_task=collections.Counter(row['env_id'] for row in rows)
    return dict(status='RUNNING_PARALLEL' if any(p.poll() is None for p in processes.values()) else 'PARALLEL_STOPPED',
        mode='four_family_processes',updated_utc=utc(),gpu=read(root/'CONFIG.json')['gpu'],
        independent_validation_eligible=len(rows),task_counts=dict(by_task),
        family_counts={f:sum(r['family']==f for r in rows) for f in FAMILIES},
        lanes={f:dict(pid=p.pid,returncode=p.poll(),**family_progress(root,f)) for f,p in processes.items()})


def run_parallel(root,max_samples=600,max_attempts=15000):
    from .manager import active_processes
    from .discovery import inventory
    root=Path(root)
    with (root/'manager.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if active_processes(root):raise RuntimeError('Another factory task is active')
        if (root/'STOP_AFTER_CURRENT').exists():raise RuntimeError('Remove STOP_AFTER_CURRENT before resuming')
        config=read(root/'CONFIG.json')
        if config['gpu']!=3:raise RuntimeError('Four-worker production is authorized only on GPU3')
        inventory(root);processes={};streams=[]
        def stop(signum,frame):raise SystemExit(128+signum)
        signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
        try:
            for family in FAMILIES:
                stream=(root/'logs'/f'family_{family}.log').open('a');streams.append(stream)
                env=dict(os.environ,EVERT_PARALLEL_OWNER=str(os.getpid()))
                command=[sys.executable,'-u','/workspace/data_construction/evert_disturbance_pipeline_v2.py',
                    '--root',str(root),'resume','--family',family,'--max-samples',str(max_samples),'--max-attempts',str(max_attempts)]
                processes[family]=subprocess.Popen(command,env=env,stdout=stream,stderr=subprocess.STDOUT,start_new_session=True)
            while True:
                report=summarize(root,processes);atomic(root/'BATCH_STATUS.json',report)
                if all(p.poll() is not None for p in processes.values()):break
                time.sleep(2)
            return report
        finally:
            # Family managers have watchdog-owned process groups. Signal the
            # managers first so they explicitly terminate their current child.
            for p in processes.values():
                if p.poll() is None:p.terminate()
            for p in processes.values():
                if p.poll() is None:
                    try:p.wait(timeout=25)
                    except subprocess.TimeoutExpired:
                        os.killpg(p.pid,signal.SIGKILL);p.wait(timeout=10)
            if processes:atomic(root/'BATCH_STATUS.json',summarize(root,processes))
            for stream in streams:stream.close()
