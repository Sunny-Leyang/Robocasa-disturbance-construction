"""Checks in physical units, with native state distance retained as a diagnostic."""
import numpy as np


def velocity_indices(model):
    linear=[];angular=[]
    # MuJoCo joint enums: free=0, ball=1, slide=2, hinge=3.
    for joint in range(model.njnt):
        kind=int(model.jnt_type[joint]);start=int(model.jnt_dofadr[joint])
        if kind==0:linear.extend(range(start,start+3));angular.extend(range(start+3,start+6))
        elif kind==1:angular.extend(range(start,start+3))
        elif kind==2:linear.append(start)
        else:angular.append(start)
    return linear,angular


def additional_metrics(model,actual,reference,actual_fk,expected):
    linear,angular=velocity_indices(model);dv=actual[1+model.nq:]-reference[1+model.nq:]
    q1=np.asarray(actual_fk.xquat);q2=np.asarray(expected.xquat)
    angle=2*np.arccos(np.clip(np.abs(np.sum(q1*q2,axis=1)),0,1))
    robot=[]
    for j in range(model.njnt):
        body=model.body_id2name(int(model.jnt_bodyid[j])) or ''
        if body.startswith(('robot','gripper')) and int(model.jnt_type[j])==3:
            q=int(model.jnt_qposadr[j]);robot.append(abs(float(actual[1+q]-reference[1+q])))
    return dict(max_body_rotation_error_rad=float(angle.max()),
        max_robot_joint_position_error_rad=max(robot,default=0.),
        max_linear_velocity_error_mps=float(np.abs(dv[linear]).max()) if linear else 0.,
        max_angular_velocity_error_radps=float(np.abs(dv[angular]).max()) if angular else 0.,
        rms_linear_velocity_error_mps=float(np.sqrt(np.mean(dv[linear]**2))) if linear else 0.,
        rms_angular_velocity_error_radps=float(np.sqrt(np.mean(dv[angular]**2))) if angular else 0.)


def fidelity_failures(metrics,config):
    checks=(('max_body_position_error_m','max_body_position_error_m','NOMINAL_BODY_POSITION_EXCEEDED'),
        ('max_eef_position_error_m','max_eef_position_error_m','NOMINAL_EEF_POSITION_EXCEEDED'),
        ('max_body_rotation_error_rad','max_body_rotation_error_rad','NOMINAL_BODY_ROTATION_EXCEEDED'),
        ('max_robot_joint_position_error_rad','max_robot_joint_position_error_rad','NOMINAL_ROBOT_JOINT_EXCEEDED'),
        ('max_linear_velocity_error_mps','max_linear_velocity_error_mps','NOMINAL_LINEAR_VELOCITY_EXCEEDED'),
        ('max_angular_velocity_error_radps','max_angular_velocity_error_radps','NOMINAL_ANGULAR_VELOCITY_EXCEEDED'))
    return [reason for metric,key,reason in checks if key in config and metrics.get(metric,float('inf'))>config[key]]


def contact_limit(names,official_peak,config,soft=False):
    """Native-pair reference permits bounded normal solver overlap, never gross penetration."""
    rigid=config.get('rigid_penetration_max_m',.001)
    gripper=any('gripper' in x for x in names)
    arm=any(x.startswith('robot') for x in names)
    if soft:return config.get('d4_soft_penetration_max_m',.005)
    if gripper:cap=config.get('gripper_contact_hard_cap_m',.003)
    elif arm:cap=config.get('robot_arm_contact_hard_cap_m',.002)
    else:cap=config.get('rigid_contact_hard_cap_m',.002)
    return max(rigid,min(cap,official_peak+config.get('native_contact_slack_m',.0005)))
