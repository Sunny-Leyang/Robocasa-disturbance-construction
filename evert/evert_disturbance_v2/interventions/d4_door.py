"""Partially close a relevant open hinge during a fixture-local Place operation."""
from . import SpanRejected


def access_subtask_is_grounded(task, name, episode_meta):
    """Resolve fixture-local labels against the original episode instruction."""
    if any(term in name.lower() for term in ('cabinet', 'fridge', 'drawer')):
        return True
    if task != 'StackCans' or name != 'StackCan':
        return False
    cabinet = episode_meta.get('fixture_refs', {}).get('cab')
    return bool(isinstance(cabinet, str) and cabinet and
                'cabinet' in episode_meta.get('lang', '').lower())


def propose(env, dep, source, task, name, event, end):
    if not access_subtask_is_grounded(task, name, source['episode_meta']):
        raise SpanRejected('PLACE_NOT_GROUNDED_TO_ACCESS_FIXTURE')
    refs = source['episode_meta'].get('fixture_refs', {})
    cabinets = [value for key, value in refs.items()
                if any(term in key.lower() for term in ('cab', 'fridge', 'pantry'))]
    sim = env.sim
    model = sim.model
    proposals = []
    for candidate_event in (event, min(end - 18, event + 8), min(end - 18, event + 16)):
        sim.set_state_from_flattened(source['states'][candidate_event])
        sim.forward()
        hinges = []
        for index in range(model.njnt):
            joint = model.joint_id2name(index) or ''
            if int(model.jnt_type[index]) != int(dep.mujoco.mjtJoint.mjJNT_HINGE):
                continue
            if not any(joint.startswith(cab + '_') for cab in cabinets) or 'door' not in joint:
                continue
            value = float(sim.data.qpos[model.jnt_qposadr[index]])
            if abs(value) > .4:
                hinges.append((abs(value), joint, value))
        for _, joint, value in sorted(hinges, reverse=True):
            for fraction in (.35, .5, .65):
                mutation = dict(object_name=None, joint_name=joint, post_qpos=[value * fraction])
                proposals.append((candidate_event, joint, mutation, None))
    if not proposals:
        raise SpanRejected('NO_OPEN_RELEVANT_ACCESS_HINGE')
    return proposals
