#!/usr/bin/env python3
"""Manage an independent, resumable EVERT disturbance factory."""
from pathlib import Path
import argparse
import json
import sys
import subprocess
import time
import os

for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS'):
    os.environ.setdefault(key,'2')

from evert_disturbance_v2.common import DEFAULT_ROOT, prepare, read


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=DEFAULT_ROOT)
    sub = parser.add_subparsers(dest='command',required=True)
    sub.add_parser('prepare')
    p = sub.add_parser('pilot')
    p.add_argument('--smoke-steps',type=int,default=32)
    sub.add_parser('status')
    p=sub.add_parser('validate');p.add_argument('--progress-path',type=Path);p.add_argument('--hdf5',type=Path);p.add_argument('--deep',action='store_true')
    sub.add_parser('qa')
    sub.add_parser('audit')
    sub.add_parser('inventory')
    p=sub.add_parser('parallel');p.add_argument('--max-samples',type=int,default=600);p.add_argument('--max-attempts',type=int,default=15000)
    p=sub.add_parser('discover');p.add_argument('--task',required=True);p.add_argument('--episode',type=int,required=True);p.add_argument('--round',type=int,default=1)
    p=sub.add_parser('physical-readback');p.add_argument('--hdf5',type=Path,required=True)
    for name in ('run','resume'):
        p=sub.add_parser(name);p.add_argument('--max-samples',type=int,default=4)
        p.add_argument('--max-attempts',type=int,default=16)
        p.add_argument('--family',choices=('D1','D2','D3','D4'))
    for name in ('check','generate'):
        p = sub.add_parser(name)
        p.add_argument('--job',required=True)
        p.add_argument('--smoke-steps',type=int)
    args = parser.parse_args()
    os.environ['EVERT_V2_CACHE_ROOT']=str(args.root/'cache')
    if args.command=='parallel':
        from evert_disturbance_v2.parallel import run_parallel
        print(json.dumps(run_parallel(args.root,args.max_samples,args.max_attempts),ensure_ascii=False,indent=2))
    elif args.command == 'inventory':
        from evert_disturbance_v2.discovery import inventory
        print(json.dumps(inventory(args.root),ensure_ascii=False,indent=2))
    elif args.command == 'discover':
        from evert_disturbance_v2.discovery import propose
        print(json.dumps(propose(args.root,args.task,args.episode,args.round),ensure_ascii=False,indent=2))
    elif args.command == 'prepare':
        print(json.dumps(prepare(args.root),ensure_ascii=False,indent=2))
    elif args.command=='audit':
        from evert_disturbance_v2.audit import report
        result=report(args.root)
        print(json.dumps({k:v for k,v in result.items() if k not in ('old_attempt_counters','old_io_examples','issues')},ensure_ascii=False,indent=2))
    elif args.command in ('run','resume'):
        from evert_disturbance_v2.manager import run_batch
        if args.max_samples<1 or args.max_attempts<1:parser.error('Positive limits required')
        print(json.dumps(run_batch(args.root,args.max_samples,args.max_attempts,family=args.family),ensure_ascii=False,indent=2))
    elif args.command == 'physical-readback':
        from evert_disturbance_v2.physical_readback import readback
        print(json.dumps(readback(args.hdf5),ensure_ascii=False,indent=2))
    elif args.command == 'validate':
        from evert_disturbance_v2.validate import validate
        report=validate(args.root,progress_path=args.progress_path,hdf5=args.hdf5,deep=args.deep)
        print(json.dumps({k:v for k,v in report.items() if k!='artifacts'},ensure_ascii=False,indent=2))
        if report['errors']:raise SystemExit(1)
    elif args.command == 'qa':
        from evert_disturbance_v2.validate import make_qa
        print(make_qa(args.root))
    elif args.command == 'status':
        from evert_disturbance_v2.manager import status
        print(json.dumps(status(args.root),ensure_ascii=False,indent=2))
    elif args.command == 'pilot':
        from evert_disturbance_v2.common import atomic,utc
        choices=[('D1','RestockBowls',17,916),('D2','DeliverStraw',27,672),
                 ('D3','AlcoholServingPrep',75,1427),('D4','ReturnWashingSupplies',21,1897)]
        queue=read(args.root/'QUEUE.json')['jobs'];results=[]
        (args.root/'logs').mkdir(exist_ok=True)
        for identity in choices:
            job=next(j for j in queue if (j['family'],j['task'],j['episode'],j['event'])==identity)
            atomic(args.root/'PILOT_STATUS.json',dict(status='RUNNING',family=job['family'],pid=__import__('os').getpid(),updated_utc=utc(),previous=results))
            with (args.root/'logs'/f'pilot_{job["family"]}.log').open('a') as f:
                run=subprocess.run([sys.executable,'-u',__file__,'--root',str(args.root),
                    'generate','--job',job['id'],'--smoke-steps',str(args.smoke_steps)],stdout=f,stderr=subprocess.STDOUT)
            result=read(args.root/'smoke'/job['family']/job['id']/'RESULT.json')
            results.append({k:result.get(k) for k in ('family','status','reason','wall_seconds','onset','timings')})
            print(json.dumps(results[-1],ensure_ascii=False),flush=True)
        atomic(args.root/'PILOT_STATUS.json',dict(status='COMPLETE',updated_utc=utc(),results=results,batch_production_started=False))
    else:
        from evert_disturbance_v2.worker import run
        if args.command=='generate':
            import fcntl
            job,=[j for j in read(args.root/'QUEUE.json')['jobs'] if j['id']==args.job]
            # Per-family ownership allows four unrelated scenes to render in parallel.
            with (args.root/('generation_'+job['family']+'.lock')).open('a') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                result=run(args.root,args.job,check_only=False,smoke_steps=args.smoke_steps)
        else:result=run(args.root,args.job,check_only=True,smoke_steps=args.smoke_steps)
        print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
