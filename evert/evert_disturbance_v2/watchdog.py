"""Process-group watchdog with bounded, auditable cancellation."""
from pathlib import Path
import os
import signal
import subprocess
import time
from .common import append,read,utc


def run_guarded(command, *, log, root, stage, timeout, progress=(), stall=180):
    root=Path(root);log=Path(log);log.parent.mkdir(parents=True,exist_ok=True)
    started=last_progress=time.monotonic();previous=None;reason=None
    def signature():
        rows=[]
        for p in map(Path,progress):
            try:
                row=read(p)
                rows.append((str(p),row.get('stage'),row.get('frame'),row.get('status'),row.get('subtask_start'),row.get('trial'),row.get('current_file')))
            except (OSError,ValueError):pass
        return rows
    with log.open('a') as stream:
        process=subprocess.Popen(command,stdout=stream,stderr=subprocess.STDOUT,start_new_session=True)
        append(root/'PROCESS_EVENTS.jsonl',dict(event='START',stage=stage,pid=process.pid,command=command,log=str(log)))
        try:
            while process.poll() is None:
                now=time.monotonic();current=signature()
                if current!=previous:previous=current;last_progress=now
                if now-started>timeout:reason='HARD_TIMEOUT'
                elif now-last_progress>stall and not any(len(r)>1 and r[1] in ('WAITING_VALIDATION_LOCK','WAITING_MANIFEST_PUBLICATION','WAITING_FORMAT_SLOT','WAITING_ARTIFACT_LOCK') for r in current):reason='NO_PROGRESS_TIMEOUT'
                if reason:
                    os.killpg(process.pid,signal.SIGTERM)
                    try:process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid,signal.SIGKILL)
                        try:process.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            append(root/'SKIPS.jsonl',dict(reason='UNKILLABLE_PROCESS_STOP_MANAGER',stage=stage,pid=process.pid,log=str(log)))
                            raise RuntimeError('Unkillable process; stopping to avoid duplicate GPU workers')
                    break
                time.sleep(.5)
        finally:
            if process.poll() is None:
                os.killpg(process.pid,signal.SIGKILL)
                process.wait(timeout=10)
    result=dict(stage=stage,returncode=process.returncode,reason=reason,seconds=time.monotonic()-started,
                last_progress=previous,log=str(log),at_utc=utc())
    append(root/'PROCESS_EVENTS.jsonl',dict(event='FINISH',**result))
    if reason:append(root/'SKIPS.jsonl',result)
    return result
