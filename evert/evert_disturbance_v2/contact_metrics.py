"""Record actual solver contact diagnostics during generation, not invented replay forces."""
import numpy as np


def snapshot(env,target_geoms,dep):
    model=env.sim.model;data=env.sim.data;target=set(target_geoms)
    max_depth=normal_force=0.;count=0
    for index,c in enumerate(data.contact[:data.ncon]):
        if not ((c.geom1 in target)!=(c.geom2 in target)):continue
        count+=1;max_depth=max(max_depth,max(0.,-float(c.dist)))
        wrench=np.zeros(6);dep.mujoco.mj_contactForce(model._model,data._data,index,wrench)
        normal_force=max(normal_force,abs(float(wrench[0])))
    return dict(contact_count=count,max_depth_m=max_depth,max_sampled_normal_force_N=normal_force,
        force_sampling='OBSERVATION_FRAME_END_OF_PHYSICS_INTERVAL_NOT_SUBSTEP_PEAK')
