import subprocess,json,sys,time
from pathlib import Path
P=Path('/data/rpcl/rpcl_production_first_20261124_v1')
for r in json.loads((P/'SCREEN_BINDINGS.v1.json').read_text()):
 if not r['cpu_probe_admitted']:continue
 with (P/(r['id']+'.log')).open('x')as f:
  try:
   q=subprocess.run([sys.executable,str(P/'fast_screen_v1.py'),r['id'],'legacy'],stdout=f,stderr=subprocess.STDOUT,timeout=240);rc=q.returncode
  except subprocess.TimeoutExpired:rc='TIMEOUT_240S'
 with (P/'runner_events.jsonl').open('a')as f:print(json.dumps(dict(id=r['id'],rc=rc,at=time.time())),file=f)
