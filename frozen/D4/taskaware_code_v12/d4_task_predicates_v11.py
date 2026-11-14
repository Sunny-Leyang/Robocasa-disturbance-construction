"""Versioned D4 1.1 online task gate; read-only at native control boundaries."""
import math

SCHEMA = 'rpcl-d4-task-aware-source-fidelity/1.1-online'


def measure(env, stage, opened):
    import numpy as np
    from robocasa.utils import object_utils as ou
    data, model = env.sim.data, env.sim.model
    robot = env.robots[0]
    if 'right' not in robot.gripper or any(k not in env.objects for k in ('bowl1','bowl2')):
        raise ValueError('D4_TASK_OBJECT_OR_GRIPPER_IDENTITY')
    hand = model.body_name2id('robot0_right_hand')
    b2 = env.obj_body_id['bowl2']
    native = {}
    for name in ('bowl1','bowl2'):
        qpos = np.asarray(data.get_joint_qpos(name+'_joint0'), dtype=float).reshape(-1)
        qvel = np.asarray(data.get_joint_qvel(name+'_joint0'), dtype=float).reshape(-1)
        native[name] = dict(qpos=qpos.tolist(), qvel=qvel.tolist(),
                            finite=bool(np.isfinite(qpos).all() and np.isfinite(qvel).all()))
    return dict(schema=SCHEMA, stage=stage, door_open=bool(opened),
        task_success=bool(env._check_success()),
        bowl2_official_closed_contact_grasp=bool(ou.check_obj_grasped(env,'bowl2')),
        bowl2_two_fingerpad_grasp_diagnostic=bool(env._check_grasp(robot.gripper['right'],env.objects['bowl2'])),
        gripper_near_bowl2=not bool(ou.gripper_obj_far(env,'bowl2')),
        bowl1_upright_15deg=bool(ou.check_obj_upright(env,'bowl1')),
        bowl1_in_bowl2=bool(ou.check_obj_in_receptacle(env,'bowl1','bowl2')),
        bowl1_cabinet_contact=bool(ou.check_obj_fixture_contact(env,'bowl1',env.cabinet)),
        bowl1_in_cabinet_full_bbox=bool(ou.obj_inside_of(env,'bowl1',env.cabinet,th=0.0)),
        bowl1_bowl2_contact=bool(env.check_contact(env.objects['bowl1'],env.objects['bowl2'])),
        hand_xyz=np.asarray(data.body_xpos[hand],dtype=float).tolist(),
        bowl2_xyz=np.asarray(data.body_xpos[b2],dtype=float).tolist(),
        native_bowls=native, native_time_s=float(data.time))


def summarize(raw, groups):
    needed=('bowl1','bowl2','cabinet_support','right_gripper')
    if not isinstance(raw,dict) or not isinstance(raw.get('native_substeps'),list):
        raise ValueError('D4_NATIVE_CONTACT_SAMPLING_MISSING')
    sets={}
    for name in needed:
        ids=groups.get(name) if isinstance(groups,dict) else None
        if not isinstance(ids,list) or not ids or any(type(i) is not int or i<0 for i in ids):
            raise ValueError('D4_NATIVE_CONTACT_GEOMS:'+name)
        sets[name]=set(ids)
    rows=[]; previous=-math.inf
    for i,row in enumerate(raw['native_substeps'],1):
        if row.get('substep')!=i or not isinstance(row.get('contacts'),list):
            raise ValueError('D4_NATIVE_CONTACT_INDEX')
        t=row.get('sim_time_s')
        if not isinstance(t,(float,int)) or not math.isfinite(t) or t<=previous:
            raise ValueError('D4_NATIVE_CONTACT_TIME')
        previous=t; active=[]
        for c in row['contacts']:
            if not isinstance(c,dict) or any(k not in c for k in
                ('geom1','geom2','signed_distance_m','normal_force_n','excluded')):
                raise ValueError('D4_NATIVE_CONTACT_FIELDS')
            a,b=c['geom1'],c['geom2']; dist=c['signed_distance_m'];force=c['normal_force_n']
            if type(a) is not int or type(b) is not int or not isinstance(dist,(int,float)) or not math.isfinite(dist):
                raise ValueError('D4_NATIVE_CONTACT_VALUE')
            if c['excluded'] or dist>0:continue
            if not isinstance(force,(float,int)) or not math.isfinite(force):
                raise ValueError('D4_NATIVE_CONTACT_FORCE_MISSING')
            if force>0:active.append((a,b))
        def has(x,y):
            return any((a in sets[x] and b in sets[y]) or (b in sets[x] and a in sets[y]) for a,b in active)
        rows.append(dict(substep=i,sim_time_s=t,
            bowl2_gripper=has('bowl2','right_gripper'),
            bowl1_bowl2=has('bowl1','bowl2'),
            bowl1_cabinet_support=has('bowl1','cabinet_support')))
    return dict(binding=raw.get('binding'),native_substeps=rows)


def assess(prev, event, contacts, *, binding, expected_substeps, legacy_l2):
    checks={}
    def test(name,value):checks[name]=bool(value)
    test('frozen_identity',prev.get('binding')==binding and event.get('binding')==binding and
         contacts.get('binding')==binding)
    test('sampled_exact_native_interval',type(expected_substeps) is int and expected_substeps>0 and
         len(contacts.get('native_substeps',[]))==expected_substeps and
         all(row.get('substep')==i for i,row in enumerate(contacts['native_substeps'],1)))
    test('task_stage_and_open_door',event.get('stage')=='place' and event.get('door_open') is True)
    test('task_not_complete',event.get('task_success') is False)
    test('official_closed_contact_grasp_at_both_boundaries',
         prev.get('bowl2_official_closed_contact_grasp') is True and
         event.get('bowl2_official_closed_contact_grasp') is True)
    test('gripper_near_bowl2',event.get('gripper_near_bowl2') is True)
    test('bowl1_upright_at_both_boundaries',prev.get('bowl1_upright_15deg') is True and
         event.get('bowl1_upright_15deg') is True)
    support=((event.get('bowl1_in_bowl2') is True and event.get('bowl1_bowl2_contact') is True) or
        (event.get('bowl1_cabinet_contact') is True and event.get('bowl1_in_cabinet_full_bbox') is True))
    test('official_bowl1_support_at_event',support)
    test('native_bowl_states_finite',all(event.get('native_bowls',{}).get(n,{}).get('finite') is True
                                  for n in ('bowl1','bowl2')))
    if checks['sampled_exact_native_interval']:
        rows=contacts['native_substeps']
        test('gripper_contact_every_native_substep',all(r.get('bowl2_gripper') is True for r in rows))
        test('bowl1_support_every_native_substep',all(r.get('bowl1_bowl2') is True or
             r.get('bowl1_cabinet_support') is True for r in rows))
    else:
        checks['gripper_contact_every_native_substep']=False
        checks['bowl1_support_every_native_substep']=False
    h0,h1=prev.get('hand_xyz',[]),event.get('hand_xyz',[])
    b0,b1=prev.get('bowl2_xyz',[]),event.get('bowl2_xyz',[])
    if all(isinstance(v,list) and len(v)==3 and all(isinstance(x,(float,int)) and math.isfinite(x)
           for x in v) for v in (h0,h1,b0,b1)):
        dh=[y-x for x,y in zip(h0,h1)];db=[y-x for x,y in zip(b0,b1)]
        hand_motion=math.sqrt(sum(x*x for x in dh))
        rel_motion=math.sqrt(sum(((b1[i]-h1[i])-(b0[i]-h0[i]))**2 for i in range(3)))
        dot=sum(x*y for x,y in zip(dh,db))
        test('shared_motion_direction',dot>0)
        test('relative_motion_bounded_by_hand_motion',rel_motion<=hand_motion)
        motion=dict(hand_translation_m=hand_motion,bowl2_translation_m=math.sqrt(sum(x*x for x in db)),
                    bowl2_relative_to_hand_change_m=rel_motion,dot_m2=dot)
    else:
        checks['shared_motion_direction']=checks['relative_motion_bounded_by_hand_motion']=False
        motion=None
    test('legacy_l2_recorded',isinstance(legacy_l2,(int,float)) and math.isfinite(legacy_l2))
    return dict(schema=SCHEMA,status='PASS_TASK_1_1' if all(checks.values()) else 'FAIL_TASK_1_1',
        checks=checks,motion=motion,legacy_full_state_l2=legacy_l2,
        legacy_l2_threshold=.09,legacy_l2_verdict='PASS' if checks['legacy_l2_recorded'] and legacy_l2<=.09 else 'FAIL_PRESERVED')
