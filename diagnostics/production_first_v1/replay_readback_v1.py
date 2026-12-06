"""Independent readback of retained source/replay vectors; never grants production admission."""
import hashlib,json,math
from pathlib import Path

def verify(result, frames):
    rows=[json.loads(line)for line in frames.splitlines()]
    assert rows and [r['frame']for r in rows]==list(range(len(rows))), 'NONCONTIGUOUS_FRAMES'
    errors=[]
    for r in rows:
        assert len(r['actual'])==len(r['source']), 'STATE_DIMENSION'
        assert all(math.isfinite(x)for x in r['actual']+r['source']), 'NONFINITE_STATE'
        e=math.sqrt(sum((a-b)**2 for a,b in zip(r['actual'],r['source'])))
        assert abs(e-r['l2'])<1e-10, 'REPORTED_ERROR_MISMATCH'
        errors.append(e)
    assert hashlib.sha256(frames).hexdigest()==result['frame_artifact_sha256'], 'FRAME_HASH'
    assert len(rows)==result['frames'], 'FRAME_COUNT'
    crossing=next((i for i,e in enumerate(errors)if e>.09),None)
    clock=all(abs(r['actual'][0]-r['source'][0])<=1e-9 for r in rows)
    passed=len(rows)==result['event']+1 and crossing is None and clock
    assert result['source_replay_screen']==('PASS'if passed else'FAIL'), 'FALSE_PASS'
    assert abs(max(errors)-result['max_l2'])<1e-10, 'MAX_ERROR'
    return dict(source_replay_screen='PASS'if passed else'FAIL',frames=len(rows),max_l2=max(errors),first_over_09=crossing,event=result['event'],event_l2=errors[-1]if len(rows)==result['event']+1 else None,admission_granted=False)
