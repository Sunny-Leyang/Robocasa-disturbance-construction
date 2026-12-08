"""Relocate an independent scene distractor onto support near the upcoming hand path."""
from ..geometry import collision_points
from . import SpanRejected


def propose(env, dep, source, cfgs, objects, carried, event, end, site_id, round_index, directions):
    np = dep.np
    distractors = [obj for obj in cfgs if obj.startswith('distr') and obj in objects and obj != carried]
    if not distractors or carried is None:
        raise SpanRejected('NO_INDEPENDENT_DISTRACTOR_OR_HELD_OBJECT_PROOF')
    role = distractors[(round_index - 1) % len(distractors)]
    sim = env.sim
    sim.set_state_from_flattened(source['states'][min(event + 8, end - 1)])
    sim.forward()
    future = np.asarray(sim.data.site_xpos[site_id]).copy()
    sim.set_state_from_flattened(source['states'][event])
    sim.forward()
    _, pose, _ = dep.engine._object_pose(env, role)
    points = collision_points(sim.model, sim.data, objects[role], dep.mujoco)
    if points is None:
        raise SpanRejected('UNSUPPORTED_DISTRACTOR_GEOMETRY')
    bottom = float(points[:, 2].min())
    model = sim.model
    tops = []
    for geom in range(model.ngeom):
        if not (model.geom_contype[geom] or model.geom_conaffinity[geom]):
            continue
        if int(model.geom_type[geom]) != int(dep.mujoco.mjtGeom.mjGEOM_BOX):
            continue
        if not any(term in (model.geom_id2name(geom) or '') for term in ('counter', 'island', 'table')):
            continue
        rotation = sim.data.geom_xmat[geom].reshape(3, 3)
        if rotation[2, 2] < .999999:
            continue
        tops.append(float(sim.data.geom_xpos[geom, 2] + model.geom_size[geom, 2]))
    tops = sorted(set(round(top, 8) for top in tops), key=lambda z: abs(z - future[2]))
    if not tops:
        raise SpanRejected('NO_SUPPORTED_WORKSPACE_POINT')

    # The downstream geometry gate checks each proposed footprint against physical support.
    proposals = []
    for radius in (.06, .12, .18):
        for direction in directions:
            xy = future[:2] + radius * direction[:2]
            for top in tops[:2]:
                delta = np.r_[xy - pose[:2], top - bottom]
                if .02 <= np.linalg.norm(delta) <= 1.:
                    proposals.append((event, role, dict(object_name=role, joint_name=None,
                                                         delta_xyz=delta.tolist()), None))
    return proposals
