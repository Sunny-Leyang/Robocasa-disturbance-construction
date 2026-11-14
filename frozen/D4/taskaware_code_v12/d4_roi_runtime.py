"""Additional, versioned D4 local visual evidence gate around the original Worker.

The original worker first checks the live sweep, collision, source L2 and visible
interior.  This module only verifies the approved local door-state ROI from the
same live control boundary, without advancing native time or changing the model.
"""
import copy
import hashlib
import json
from pathlib import Path

import mujoco
import numpy as np
from PIL import Image, ImageDraw


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def roi_metrics(before, after, rgb0, rgb1, rect, gate):
    x0, y0, x1, y1 = rect
    a, b = before[y0:y1, x0:x1], after[y0:y1, x0:x1]
    ra, rb = rgb0[y0:y1, x0:x1], rgb1[y0:y1, x0:x1]
    p0, p1 = int(a.sum()), int(b.sum())
    union, overlap = int((a | b).sum()), int((a & b).sum())
    lost, gained = int((a & ~b).sum()), int((~a & b).sum())
    changed = int(np.any(np.abs(ra.astype(np.int16) - rb.astype(np.int16)) > gate['rgb_channel_abs_delta_threshold'], axis=2).sum())
    if not min(p0, p1):
        motion = 0.
    else:
        motion = float(np.linalg.norm(np.argwhere(a).mean(axis=0) - np.argwhere(b).mean(axis=0)))
    row = dict(door_pixels_before=p0, door_pixels_after=p1, door_mask_union_pixels=union,
               door_mask_overlap_pixels=overlap, door_mask_xor_pixels=lost+gained,
               door_mask_loss_pixels=lost, door_mask_gain_pixels=gained,
               door_mask_xor_fraction_of_union=(lost+gained)/union if union else 0.,
               door_mask_iou=overlap/union if union else 0.,
               door_centroid_motion_px=motion, rgb_changed_pixels=changed)
    row['passes_numeric_contract'] = (
        min(p0,p1)>=gate['door_pixels_each_state_min']
        and lost+gained>=gate['door_mask_xor_pixels_min']
        and lost>=gate['door_mask_loss_pixels_min']
        and gained>=gate['door_mask_gain_pixels_min']
        and row['door_mask_xor_fraction_of_union']>=gate['door_mask_xor_fraction_of_union_min']
        and motion>=gate['door_centroid_motion_px_min']
        and changed>=gate['rgb_changed_pixels_min'])
    return row


def roi_rect(before, after, contract):
    h,w=before.shape
    inset=contract['region']['image_inset_px']
    pad=contract['region']['padding_px']
    yy,xx=np.where((before|after)[inset:h-inset,inset:w-inset])
    if not len(xx):raise ValueError('D4_ROI_DOOR_INTERIOR_EMPTY')
    xx+=inset;yy+=inset
    return [max(inset,int(xx.min())-pad),max(inset,int(yy.min())-pad),
            min(w-inset,int(xx.max())+pad+1),min(h-inset,int(yy.max())+pad+1)]


def check_live(evidence,env,distance,spec,root,original_door):
    original_door(evidence,env,distance,spec,root)
    bound=spec['physical_contract']['roi_contract']
    contract_path=Path(bound['path'])
    if sha(contract_path)!=bound['sha256']:
        raise ValueError('D4_ROI_CONTRACT_HASH_MISMATCH')
    contract=json.loads(contract_path.read_text())
    if contract['schema']!='rpcl-d4-local-observability/1.0' or contract['status']!='USER_RESEARCH_PROTOCOL_APPROVED':
        raise ValueError('D4_ROI_CONTRACT_NOT_APPROVED')
    camera=contract['official_camera']
    if camera!=spec['execution']['camera']:
        raise ValueError('D4_ROI_CAMERA_NOT_FROZEN')
    model,data=env.sim.model,env.sim.data
    raw=model._model
    joint=spec['physical_contract']['access_joint']
    jid=model.joint_name2id(joint)
    jadr,dadr=int(model.jnt_qposadr[jid]),int(model.jnt_dofadr[jid])
    before=copy.copy(data._data)
    trial=copy.copy(data._data)
    target=float(spec['physical_contract']['mutation']['joint_value'])
    trial.qpos[jadr]=target
    trial.qvel[dadr]=0.
    mujoco.mj_forward(raw,trial)
    if before.time!=trial.time or float(trial.qpos[jadr])!=target:
        raise ValueError('D4_ROI_STATIC_PAIR_STATE')
    import rpcl_batch_worker as worker
    visual=worker.geometry_ids(model,worker.descendants(model,model.jnt_bodyid[jid]),False)
    if not visual:raise ValueError('D4_ROI_NATIVE_DOOR_GEOMS_MISSING')
    rgb=[];masks=[]
    with mujoco.Renderer(raw,height=contract['image_height_px'],width=contract['image_width_px']) as renderer:
        for state in (before,trial):
            renderer.update_scene(state,camera=camera)
            rgb.append(renderer.render().copy())
            renderer.enable_segmentation_rendering()
            renderer.update_scene(state,camera=camera)
            seg=renderer.render().copy()
            renderer.disable_segmentation_rendering()
            masks.append(np.isin(seg[...,0],list(visual)) &
                         (seg[...,1]==int(mujoco.mjtObj.mjOBJ_GEOM)))
    for img,name in zip(rgb,('door_event_before.png','door_event_proposed.png')):
        if not np.array_equal(img,np.asarray(Image.open(root/name).convert('RGB'))):
            raise ValueError('D4_ROI_RENDER_NOT_BOUND_TO_ORIGINAL_WORKER:'+name)
    rect=roi_rect(masks[0],masks[1],contract)
    measured=roi_metrics(masks[0],masks[1],rgb[0],rgb[1],rect,contract['static_pair_thresholds'])
    negative=roi_metrics(masks[0],masks[0],rgb[0],rgb[0],rect,contract['static_pair_thresholds'])
    if negative['passes_numeric_contract'] or negative['door_mask_xor_pixels'] or negative['rgb_changed_pixels']:
        raise ValueError('D4_ROI_NEGATIVE_CONTROL_FAILED')
    record=dict(schema=contract['schema'],execution_id=spec['execution_id'],episode=spec['episode'],
                event=spec['event'],camera=camera,joint=joint,before_angle_rad=float(before.qpos[jadr]),
                target_angle_rad=target,native_time=float(before.time),roi_xyxy_half_open=rect,
                metrics=measured,self_comparison_control=negative,
                contract_sha256=bound['sha256'],source_event_state_sha256=spec['physical_contract']['source_event_state_sha256'],
                status='PASS_ONLINE_ROI' if measured['passes_numeric_contract'] else 'FAIL_ONLINE_ROI')
    path=root/'door_roi_event.json'
    with path.open('x') as f:json.dump(record,f,indent=2,allow_nan=False)
    for image,label in zip(rgb,('before','proposed')):
        rendered=Image.fromarray(image)
        overlay=rendered.copy()
        ImageDraw.Draw(overlay).rectangle([rect[0],rect[1],rect[2]-1,rect[3]-1],outline=(255,32,32),width=3)
        overlay.save(root/f'door_roi_{label}.png')
    evidence.log({'d4_online_local_roi':dict(status=record['status'],result_sha256=sha(path),
                                          roi_xyxy_half_open=rect,metrics=measured)})
    if not measured['passes_numeric_contract']:
        raise ValueError('D4_LOCAL_ROI_REJECTED')
