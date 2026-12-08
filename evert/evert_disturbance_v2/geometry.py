"""Conservative support by a union of coplanar physical countertop boxes."""
import itertools
import numpy as np


def rectangle_covered(bounds,rectangles,tolerance=1e-9):
    x0,y0,x1,y1=bounds
    xs=sorted({x0,x1,*[max(x0,min(x1,x)) for r in rectangles for x in (r[0],r[2])]})
    for left,right in zip(xs,xs[1:]):
        if right-left<=tolerance:continue
        x=(left+right)/2;intervals=sorted((r[1],r[3]) for r in rectangles if r[0]<=x<=r[2])
        reached=y0
        for bottom,top in intervals:
            if bottom>reached+tolerance:break
            if top>=reached:reached=max(reached,top)
        if reached<y1-tolerance:return False
    return bool(rectangles)


def collision_points(model,data,geoms,mujoco):
    parts=[]
    for g in geoms:
        kind=int(model.geom_type[g])
        if kind==int(mujoco.mjtGeom.mjGEOM_MESH):
            mesh=int(model.geom_dataid[g]);start=int(model.mesh_vertadr[mesh]);count=int(model.mesh_vertnum[mesh]);points=np.asarray(model.mesh_vert[start:start+count])
        elif kind==int(mujoco.mjtGeom.mjGEOM_BOX):
            points=np.asarray(list(itertools.product((-1,1),repeat=3)))*model.geom_size[g]
        else:return None
        parts.append(points@data.geom_xmat[g].reshape(3,3).T+data.geom_xpos[g])
    return np.concatenate(parts) if parts else None


def support_union(model,data,affected,physical,dep,margin=.025):
    points=collision_points(model,data,affected,dep.mujoco)
    if points is None:return None
    bottom=float(points[:,2].min());rectangles=[];ids=[]
    for g in physical-affected:
        if int(model.geom_type[g])!=int(dep.mujoco.mjtGeom.mjGEOM_BOX):continue
        rot=data.geom_xmat[g].reshape(3,3)
        if rot[2,2]<.999999:continue
        # Only exact world-axis-aligned rectangular tops; other rotations keep
        # the original single-box proof, avoiding an optimistic bounding box.
        if not np.allclose(np.sort(np.abs(rot[:2,:2]),axis=0),[[0,0],[1,1]],atol=1e-6):continue
        half=model.geom_size[g];top=data.geom_xpos[g]+rot[:,2]*half[2]
        if not -.001<=bottom-top[2]<=.003:continue
        corners=np.asarray(list(itertools.product((-1,1),repeat=2)))*half[:2]
        world=corners@rot[:2,:2].T+top[:2]
        lo=world.min(axis=0);hi=world.max(axis=0);rectangles.append((*lo,*hi));ids.append(g)
    lo=points[:,:2].min(axis=0)-margin;hi=points[:,:2].max(axis=0)+margin
    if rectangle_covered((*lo,*hi),rectangles):
        return dict(proof='ENTIRE_EXPANDED_COLLISION_FOOTPRINT_COVERED_BY_COPLANAR_PHYSICAL_BOX_UNION',
            support_geom_ids=ids,footprint_margin_m=margin,bottom_z_m=bottom,bounds_xy=[*lo,*hi])
    return None


def access_interference(env,job,source,dep):
    """A closed access door must newly obstruct the recorded upcoming robot path.

    This is a kinematic counterfactual on native saved states, not a claim that
    the perturbed rollout must fail. Immediate injection safety is checked first.
    """
    model=env.sim.model;mutation=job['mutation'];jid=model.joint_name2id(mutation['joint_name']);q=int(model.jnt_qposadr[jid])
    target=float(mutation['post_qpos'][0]);event=job['event'];end=source['span'][1]
    from .worker import body_geoms
    targets=body_geoms(model,int(model.jnt_bodyid[jid]))
    robot={g for g,b in enumerate(model.geom_bodyid) if (model.body_id2name(int(b)) or '').startswith(('robot','gripper'))}
    body=job.get('recipe_provenance',{}).get('carried_object')
    if body in env.obj_body_id:robot.update(body_geoms(model,env.obj_body_id[body]))
    fk=dep.mujoco.MjData(model._model)
    def pairs():
        return {(min(int(c.geom1),int(c.geom2)),max(int(c.geom1),int(c.geom2))) for c in fk.contact[:fk.ncon]
            if c.dist<-.0002 and ((c.geom1 in targets and c.geom2 in robot) or (c.geom2 in targets and c.geom1 in robot))}
    frames=np.arange(event+1,end,dtype=int)
    for frame in frames:
        state=source['states'][int(frame)];fk.qpos[:]=state[1:1+model.nq];fk.qvel[:]=state[1+model.nq:];fk.time=state[0]
        if abs(target)>=abs(float(fk.qpos[q]))-.05:continue
        dep.mujoco.mj_forward(model._model,fk);baseline=pairs()
        fk.qpos[q]=target;dep.mujoco.mj_forward(model._model,fk);introduced=pairs()-baseline
        if introduced:
            return dict(verified=True,source_frame=int(frame),newly_obstructed_native_pairs=[list(p) for p in sorted(introduced)],
                evidence='COUNTERFACTUAL_DOOR_POSE_NEWLY_INTERSECTS_NATIVE_UPCOMING_ROBOT_OR_HELD_OBJECT_PATH')
    return dict(verified=False,frames_checked=frames.tolist(),reason='NO_PROVEN_ACCESS_INTERFERENCE')
