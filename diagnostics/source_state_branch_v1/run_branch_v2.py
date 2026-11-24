import subprocess,sys,json
from pathlib import Path
P=Path('/data/rpcl/rpcl_source_state_branch_20261124_v1')
ids=['87d5e88b4f07278e1da67c1bd7e6090828f4acc29d9885dcf6488116c1d0c217','1bdfdf29839adf1261829c97e6efad7f872e94d9e79da79cfe0102aff45674d0','e603c2a07edd90f10f59cdaf6f9641bba740121b2bde83619035fd7727ac49e4']
for ident in ids:
 with (P/(ident+'.v2.log')).open('x')as f:
  try:rc=subprocess.run([sys.executable,str(P/'branch_cpu_v2.py'),ident],stdout=f,stderr=subprocess.STDOUT,timeout=180).returncode
  except subprocess.TimeoutExpired:rc='INFRASTRUCTURE_TIMEOUT_180S'
 with (P/'RUN_EVENTS.v2.jsonl').open('a')as f:print(json.dumps(dict(id=ident,rc=rc)),file=f)
