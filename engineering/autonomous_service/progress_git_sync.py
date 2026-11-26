"""Optional deterministic single-file Git sync using an operator-provisioned checkout/auth."""
from pathlib import Path
import subprocess,json,time,fcntl,os
BRANCH='dev/source-state-continuous-20261124'

def sync(config,source):
 c=config.get('progress_git',{})
 if not c.get('enabled'):return dict(status='REMOTE_AUTH_NOT_CONFIGURED',llm_required=False)
 repo=Path(c['worktree']);target=Path('monitoring/PUBLIC_STATUS.json');state=Path(source).with_name('GIT_SYNC_STATE.json')
 env=dict(os.environ,GIT_TERMINAL_PROMPT='0')
 def git(*args):return subprocess.run(['git','-C',str(repo),*args],capture_output=True,text=True,timeout=30,env=env,stdin=subprocess.DEVNULL)
 with Path(source).with_name('git_sync.lock').open('a')as lock:
  try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:return dict(status='SYNC_IN_PROGRESS')
  if state.exists()and time.time()-json.loads(state.read_text())['at_unix']<600:return dict(status='SYNC_INTERVAL_WAIT')
  result=dict(at_unix=time.time(),status='SYNC_FAILED',llm_required=False)
  try:
   remote=git('config','--get','remote.origin.url');url=remote.stdout.strip()
   if remote.returncode or url not in ('git@github.com:Sunny-Leyang/rpcl-disturbance-data-construction-pipeline.git','https://github.com/Sunny-Leyang/rpcl-disturbance-data-construction-pipeline.git'):raise ValueError('EXPECTED_PRIVATE_PROJECT_REMOTE_REQUIRED')
   if git('branch','--show-current').stdout.strip()!=BRANCH:raise ValueError('EXPECTED_DEVELOPMENT_BRANCH_REQUIRED')
   if git('status','--porcelain').stdout.strip():raise ValueError('SYNC_WORKTREE_NOT_CLEAN_PRESERVE_OPERATOR_CHANGES')
   if git('fetch','--quiet','origin',BRANCH).returncode:raise ValueError('FETCH_AUTH_OR_NETWORK_FAILED')
   if git('merge','--ff-only','FETCH_HEAD').returncode:raise ValueError('NON_FAST_FORWARD_REQUIRES_OPERATOR_REVIEW')
   dest=repo/target;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(Path(source).read_bytes())
   if git('add','--',str(target)).returncode:raise ValueError('STATUS_STAGE_FAILED')
   if git('diff','--cached','--quiet','--',str(target)).returncode==0:result['status']='NO_STATUS_CHANGE'
   else:
    if git('commit','-m','Update autonomous RPCL operational status','--',str(target)).returncode:raise ValueError('STATUS_COMMIT_IDENTITY_OR_HOOK_FAILED')
    if git('push','origin','HEAD:refs/heads/'+BRANCH).returncode:raise ValueError('PUSH_AUTH_NETWORK_OR_BRANCH_ADVANCE_FAILED_LOCAL_COMMIT_PRESERVED')
    result['status']='SANITIZED_STATUS_PUSHED'
  except(ValueError,OSError,subprocess.TimeoutExpired)as e:result['reason']=str(e)
  # Never record Git stderr, credential URLs, tokens, or raw data paths.
  state.write_text(json.dumps(result,indent=2));return result
