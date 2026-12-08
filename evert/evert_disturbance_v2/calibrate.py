"""CPU-only normal-contact and no-intervention replay diagnostics; never changes sources."""
from pathlib import Path
import json,time
from .common import atomic,read,utc


def sample(root,job_id):
    from .worker import dependencies,load_source,make_env,body_geoms,native_step,fidelity
    root=Path(root);config=read(root/'CONFIG.json');job,=[j for j in read(root/'QUEUE.json')['jobs'] if j['id']==job_id]
    out=root/'calibration'/job_id;out.mkdir(parents=True,exist_ok=True)
    dep=dependencies(False,3);np=dep.np;started=time.monotonic();source=load_source(dep,job)
    event=job['event'];begin=event-8;env,_=make_env(dep,source,begin)
    try:
        cadence=dep.cadence_plan(source['states'][:,0],env.model_timestep);trace=[]
        for frame in range(begin,min(len(source['states']),event+33)):
            trace.append(dict(frame=frame,**fidelity(env,source['states'][frame],dep)))
            if frame+1<min(len(source['states']),event+33):native_step(env,source,frame,cadence,dep)
        model=env.sim.model;fk=dep.mujoco.MjData(model._model);pair_peaks={};samples=[]
        for frame,state in enumerate(source['states']):
            if frame%100==0:atomic(out/'STATUS.json',dict(stage='OFFICIAL_CONTACT_SCAN',frame=frame,updated_utc=utc()))
            fk.qpos[:]=state[1:1+model.nq];fk.qvel[:]=state[1+model.nq:];fk.time=state[0];dep.mujoco.mj_forward(model._model,fk)
            for contact in fk.contact[:fk.ncon]:
                depth=max(0.,-float(contact.dist))
                if depth<=0:continue
                names=sorted([model.geom_id2name(int(contact.geom1)),model.geom_id2name(int(contact.geom2))]);key='|'.join(names)
                if depth>pair_peaks.get(key,0):pair_peaks[key]=depth
                if any('gripper' in n for n in names):samples.append(depth)
        result=dict(at_utc=utc(),job=job,frames=len(source['states']),normal_gripper_contact_count=len(samples),
            normal_gripper_depth_quantiles_m={str(q):float(np.quantile(samples,q)) for q in (.5,.9,.99,1.)} if samples else {},
            official_pair_peak_depth_m=pair_peaks,replay_trace=trace,wall_seconds=time.monotonic()-started)
        atomic(out/'CALIBRATION.json',result);atomic(out/'STATUS.json',dict(stage='COMPLETE',updated_utc=utc()))
        return result
    finally:env.close()
