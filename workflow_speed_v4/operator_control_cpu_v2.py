"""Recover only the frozen CPU service; never select a GPU bootstrap."""
import hashlib,json,os,shlex,subprocess,sys,time
from pathlib import Path
R=Path('/data/rpcl/rpcl_autonomous_taskfirst_20261122_v1')
P=Path('/data/rpcl/rpcl_stageb_recovery_20261123_v1/workflow_speed_v4')
C=P/'CONFIG.cpu_speed.v4.json'
EXPECTED='72d3ab9803eee23f3feeaf228c427af5e49145f8dfe01eee6ef285d40616b18e'
def main(args):
 if args==['status']:os.execv(str(R/'rpcl_status'),[str(R/'rpcl_status')])
 if args==['stop']:
  path=R/'STOP'
  if not path.exists():
   with path.open('x')as f:f.write('OPERATOR_REQUESTED_SAFE_DRAIN\n')
  print('已请求CPU服务安全停止；未终止物理Worker。');return
 if args!=['start','--cpu-only']:raise SystemExit('GPU派发等待800目标和首次Task gate；使用start --cpu-only、status或stop。')
 if subprocess.run(['tmux','has-session','-t','rpcl_taskfirst_auto_v1'],capture_output=True).returncode==0:
  print('现有CPU服务已运行，未重复启动。');return
 if hashlib.sha256(C.read_bytes()).hexdigest()!=EXPECTED:raise SystemExit('CPU_CONFIG_CHANGED')
 cfg=json.loads(C.read_text())
 if not cfg['source_only_supervision']or cfg['gpu_dispatch_authorized']is not False:raise SystemExit('CPU_ONLY_REQUIRED')
 for ref in cfg['components']:
  if hashlib.sha256(Path(ref['path']).read_bytes()).hexdigest()!=ref['sha256']:raise SystemExit('COMPONENT_CHANGED:'+ref['path'])
 state=json.loads((R/'SUPERVISOR_STATUS.json').read_text())
 if state['status']not in('DRAINED','BLOCKED_CPU_SUPPLIER_EXITED'):raise SystemExit('WAIT_FOR_SAFE_DRAIN_OR_INSPECT_EXISTING_SERVICE')
 stopped=R/'STOP'
 if stopped.exists():stopped.rename(R/'operator_stops'/('STOP.cpu_speed.'+str(time.time_ns())))
 subprocess.run(['tmux','new-session','-d','-s','rpcl_taskfirst_auto_v1','-c','/workspace',shlex.join(['/opt/conda/bin/python','-B',str(P/'boot_cpu_speed_v4.py')])],check=True)
 print('已恢复冻结CPU补给服务；GPU派发保持关闭。')
if __name__=='__main__':main(sys.argv[1:])
