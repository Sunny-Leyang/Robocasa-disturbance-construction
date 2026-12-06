"""CPU fake-render and real HDF5 tests. No CUDA or MuJoCo environment created."""
import ast
import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest

import h5py
import numpy as np

from d3_streaming_io import StreamingRGB, encode_video_from_hdf5
from rpcl_native256_media_v1 import (PIXEL_A, bind_args_from_job, camera_geometry,
    canonical_from_native, make_frozen_media_contract, media_contract,
    patch_worker_native_media, physical_semantics_sha256, render_sample,
    validate_hdf5_native_media, record_video_time_mapping)
from rpcl_generation_v2 import VERSION
from rpcl_v2_artifacts import extract_window
from test_export_semantics_integration import export_functions


class FakeSim:
    def __init__(self):
        self.model=SimpleNamespace(camera_name2id=lambda n:0,cam_fovy=np.array([45.]),
            cam_sensorsize=np.zeros((1,2)),cam_orthographic=np.array([False]),
            cam_intrinsic=np.zeros((1,4)),body_name2id=lambda n:1,nbody=2,
            body_parentid=np.array([0,0]),geom_bodyid=np.array([1]))
        self.data=SimpleNamespace(time=.5,cam_xmat=np.eye(3).reshape(1,9),cam_xpos=np.array([[1.,2.,3.]]),
            qacc_warmstart=np.zeros(3),ctrl=np.zeros(2),qpos=np.zeros(3),qvel=np.zeros(3))
        self.calls=[];self.mutate=False
    def get_state(self):
        return SimpleNamespace(flatten=lambda:np.r_[self.data.time,self.data.qpos,self.data.qvel])
    def render(self,*,height,width,camera_name,segmentation=False):
        self.calls.append((height,width,camera_name,segmentation))
        if self.mutate:self.data.qpos[0]+=.01
        if segmentation:
            a=np.zeros((height,width,2),dtype=np.int32);a[...,0]=5;return a
        x=np.zeros((height,width,3),dtype=np.uint8)
        x[...,0]=np.arange(width,dtype=np.uint8)
        x[...,1]=np.arange(height,dtype=np.uint8)[:,None]
        x[...,2]=int(self.data.time*10)
        return x


def fixture(path,family='D2'):
    n,e=19,9;env=SimpleNamespace(sim=FakeSim());records=[]
    physical={'role':'fixture','object_bodies':['object_main'],'binding':{'execution_sha256':'old'}}
    role_path=path.parent/'role.json'
    if not role_path.exists():role_path.write_text('{"fixture":"EXPLICIT_CPU_TEST_DATA"}')
    frozen=make_frozen_media_contract(family=family,camera='fixture_camera',
        roles={'fixture_object':['object_main']},role_evidence={'path':str(role_path),
        'sha256':hashlib.sha256(role_path.read_bytes()).hexdigest()},physical_contract=physical,frames=n)
    contract_path=path.with_suffix('.MEDIA_CONTRACT.json')
    contract_path.write_text(json.dumps(frozen))
    rgb=StreamingRGB(path,n,368,640,native_height=256,native_width=256)
    for i in range(n):
        env.sim.data.time=.5+i*.05
        native,canonical,record=render_sample(env,'fixture_camera',i,.5+i*.05,i*.05,20.,
            i if i<n-1 else -1,roles=frozen['roles'],capture_roles=e-8<=i<e+9,
            qa_sink=rgb.append_qa)
        record['sampling_phase']='FRAME_E_PRE_INJECTION'if i==e else 'FIXTURE_CONTROL_BOUNDARY'
        records.append(record);rgb.append_media(native,canonical)
    labels=np.zeros(n-1);labels[e:]=1
    metadata={'event':{'intervention_frame':e},'camera_name':'fixture_camera','episode_id':'fixture',
        'media_representation':media_contract('fixture_camera',20.),'native_media_frozen_contract':frozen,
        'native_media_contract_binding':{'path':str(contract_path),
            'sha256':hashlib.sha256(contract_path.read_bytes()).hexdigest()},
        'generation_protocol_v2':{'version':VERSION,'full_rollout_required':True,'injection_transition':e,
            'execution_id':'fixture','test_contract_sha256':'fixture',
            'plan':dict(event_transition=e,frame_start=e-8,frame_end_exclusive=e+9,
                        subtask_start=0,subtask_end_exclusive=n,official_stage='place',
                        official_subtask_name='FixturePickPlace')}}
    save=export_functions()['_save_hdf5']
    save(path=path,rgb=rgb,state=np.zeros((n,3)),action=np.zeros((n-1,12)),
        embodied_state=np.zeros((n-1,26)),timestamps=np.arange(n)*.05,
        disturbance_labels=labels,verification_labels=labels,next_reward=np.zeros(n),
        next_done=np.zeros(n,dtype=bool),source_next_reward=np.ones(n),source_next_done=np.ones(n,dtype=bool),
        subtask_idx=np.zeros(n),subtask_stage=np.zeros(n),task_index=np.zeros(n),metadata=metadata,
        env_id='fixture',episode_id='fixture',task_name='FixtureTask',source='pretrain',
        source_native_times=.5+np.arange(n)*.05,runtime_sim_times=.5+np.arange(n)*.05,
        native_media_records=records)
    return env,frozen


class NativeMediaTests(unittest.TestCase):
    def test_direct_native_capture_uses_256_and_keeps_original_qa_render(self):
        env=SimpleNamespace(sim=FakeSim())
        native,canonical,record=render_sample(env,'fixture',0,.5,0.,20.,0)
        self.assertEqual(env.sim.calls,[(256,256,'fixture',False),(368,640,'fixture',False)])
        self.assertEqual(native.shape,(256,256,3));self.assertEqual(canonical.shape,(368,640,3))
        self.assertTrue((canonical[:,:136]==0).all());self.assertTrue((canonical[:,504:]==0).all())
        self.assertEqual(record['state_before_sha256'],record['state_after_sha256'])

    def test_old_wide_frames_cannot_be_relabelled_native(self):
        with self.assertRaisesRegex(ValueError,'DIRECT_NATIVE256'):
            canonical_from_native(np.zeros((368,640,3),dtype=np.uint8))

    def test_render_state_mutation_is_rejected_without_restoring_or_stepping(self):
        env=SimpleNamespace(sim=FakeSim());env.sim.mutate=True
        with self.assertRaisesRegex(ValueError,'CHANGED_NATIVE_SIMULATION_STATE'):
            render_sample(env,'fixture',0,.5,0.,20.,0)
        self.assertGreater(env.sim.data.qpos[0],0)

    def test_sensor_camera_does_not_guess_intrinsics_from_fovy(self):
        env=SimpleNamespace(sim=FakeSim());env.sim.model.cam_sensorsize[0]=[.03,.02]
        with self.assertRaisesRegex(ValueError,'EXPLICIT_PROJECTION_ADAPTER'):
            camera_geometry(env,'fixture')

    def test_orthographic_unknown_and_calibrated_projection_fail_closed(self):
        env=SimpleNamespace(sim=FakeSim());env.sim.model.cam_orthographic[0]=True
        with self.assertRaisesRegex(ValueError,'ONLY_EXPLICIT_PERSPECTIVE'):
            camera_geometry(env,'fixture')
        env.sim.model.cam_orthographic[0]=False;env.sim.model.cam_intrinsic[0,0]=.2
        geometry=camera_geometry(env,'fixture')
        self.assertEqual(geometry['projection_selection'],'PERSPECTIVE_AND_ZERO_SENSOR_SIZE_USE_FOVY')
        env.sim.model.cam_sensorsize[0]=[.03,.02]
        with self.assertRaisesRegex(ValueError,'SENSOR_CAMERA'):
            camera_geometry(env,'fixture')
        del env.sim.model.cam_orthographic
        with self.assertRaisesRegex(ValueError,'ONLY_EXPLICIT_PERSPECTIVE'):
            camera_geometry(env,'fixture')

    def test_projection_and_gl_to_cv_axes_are_explicit(self):
        env=SimpleNamespace(sim=FakeSim());g=camera_geometry(env,'fixture')
        cv=np.asarray(g['cv_from_world']);k=np.asarray(g['intrinsics_native256'])
        world=np.array([1.,2.,2.,1.]);point=cv@world
        self.assertGreater(point[2],0)
        pixel=k@point[:3];pixel/=pixel[2]
        np.testing.assert_allclose(pixel,[127.5,127.5,1.])
        np.testing.assert_allclose(PIXEL_A@pixel,[319.5,183.5,1.])
        np.testing.assert_allclose(np.asarray(g['intrinsics_qa']),PIXEL_A@k)

    def test_actual_cpu_mujoco_perspective_camera_schema_without_gpu_or_steps(self):
        import mujoco
        model=mujoco.MjModel.from_xml_string('<mujoco><worldbody><camera name="cam" pos="0 0 1" fovy="45"/></worldbody></mujoco>')
        data=mujoco.MjData(model)
        mujoco.mj_forward(model,data) # Derived camera matrices only; no mj_step or environment.
        class ModelProxy:
            def __getattr__(self,name):return getattr(model,name)
            def camera_name2id(self,name):return mujoco.mj_name2id(model,mujoco.mjtObj.mjOBJ_CAMERA,name)
        geometry=camera_geometry(SimpleNamespace(sim=SimpleNamespace(model=ModelProxy(),data=data)),'cam')
        self.assertFalse(geometry['orthographic'])
        self.assertEqual(geometry['projection'],'MUJOCO_FOVY_PINHOLE')
        initial=np.array(geometry['intrinsics_native256'])
        model.cam_intrinsic[0,:2]=[.02,.03]
        changed=camera_geometry(SimpleNamespace(sim=SimpleNamespace(model=ModelProxy(),data=data)),'cam')
        np.testing.assert_array_equal(initial,changed['intrinsics_native256'])
        camera=mujoco.MjvCamera();camera.type=mujoco.mjtCamera.mjCAMERA_FIXED;camera.fixedcamid=0
        scene=mujoco.MjvScene(model,maxgeom=10);option=mujoco.MjvOption()
        mujoco.mjv_updateScene(model,data,option,None,camera,mujoco.mjtCatBit.mjCAT_ALL,scene)
        top_before=float(scene.camera[0].frustum_top)
        model.cam_sensorsize[0]=[.03,.02]
        mujoco.mjv_updateScene(model,data,option,None,camera,mujoco.mjtCatBit.mjCAT_ALL,scene)
        self.assertNotEqual(top_before,float(scene.camera[0].frustum_top))
        with self.assertRaisesRegex(ValueError,'SENSOR_CAMERA'):
            camera_geometry(SimpleNamespace(sim=SimpleNamespace(model=ModelProxy(),data=data)),'cam')

    def test_all_four_families_real_writer_and_independent_native_readback(self):
        with tempfile.TemporaryDirectory()as tmp:
            for family in ('D1','D2','D3','D4'):
                path=Path(tmp)/(family+'.hdf5');fixture(path,family)
                result=validate_hdf5_native_media(path,expected_family=family)
                self.assertEqual(result['frames'],19);self.assertEqual(result['role_coverage_recorded_frames'],17)
                self.assertTrue(result['native256']);self.assertFalse(result['supervision_ready'])
                with h5py.File(path)as h:
                    self.assertFalse(h['runtime_result_valid'][-1]);self.assertFalse(h['disturbance_supervision_valid'][:].any())
                    self.assertEqual(float(h['next.reward'][0]),0);self.assertEqual(float(h['source_next.reward'][0]),1)

    def test_extract_actual_17_frame_window_preserves_both_views_and_global_mapping(self):
        with tempfile.TemporaryDirectory()as tmp:
            full=Path(tmp)/'full.hdf5';window=Path(tmp)/'window.hdf5';fixture(full,'D4')
            before=hashlib.sha256(full.read_bytes()).hexdigest()
            extract_window(full,window,evidence_only=True)
            result=validate_hdf5_native_media(window,expected_family='D4')
            self.assertEqual(result['frames'],17)
            with h5py.File(window)as h:
                np.testing.assert_array_equal(h['source_frame_index'][:],np.arange(1,18))
                np.testing.assert_array_equal(h['media_action_index'][:],np.arange(1,18))
            self.assertEqual(before,hashlib.sha256(full.read_bytes()).hexdigest())

    def test_tampered_canonical_pixels_fail_all_families(self):
        with tempfile.TemporaryDirectory()as tmp:
            for family in ('D1','D2','D3','D4'):
                p=Path(tmp)/(family+'.hdf5');fixture(p,family)
                with h5py.File(p,'r+')as h:h['rgb'][2,10,140,0]^=1
                with self.assertRaisesRegex(ValueError,'CANONICAL_MUST_DERIVE'):
                    validate_hdf5_native_media(p,expected_family=family)

    def test_tampered_native_pixels_and_time_camera_action_each_fail(self):
        changes=[('rgb_native256',(2,1,1,0),200,'NATIVE_CAPTURE_PIXELS'),
            ('media_pts',2,12.,'CLOCK_MAP'),('media_action_index',2,9,'CLOCK_MAP'),
            ('camera_intrinsics_native256',(2,0,0),2.,'PROJECTION_MAPPING'),
            ('camera_cv_from_world',(2,0,3),2.,'EXTRINSIC_BINDING')]
        with tempfile.TemporaryDirectory()as tmp:
            for number,(name,index,value,reason)in enumerate(changes):
                p=Path(tmp)/(str(number)+'.hdf5');fixture(p)
                with h5py.File(p,'r+')as h:h[name][index]=value
                with self.assertRaisesRegex(ValueError,reason):validate_hdf5_native_media(p)

    def test_missing_role_unknown_is_not_media_pass(self):
        with tempfile.TemporaryDirectory()as tmp:
            p=Path(tmp)/'missing.hdf5';fixture(p)
            with h5py.File(p,'r+')as h:
                x=json.loads(h['media_capture_records_json'][2]);x['role_coverage']={'status':'UNKNOWN_ROLE_BINDING'}
                h['media_capture_records_json'][2]=json.dumps(x)
            with self.assertRaisesRegex(ValueError,'REAL_ROLE_SEGMENTATION_REQUIRED'):
                validate_hdf5_native_media(p)

    def test_worker_binding_preserves_task_physics_and_rejects_missing_job_contract(self):
        source='''"""fixture"""\nfrom __future__ import annotations\ndef original_safety(env):\n    return env.existing_physical_gate()\ndef main(spec,args):\n    return replay_and_inject(root,episode,args,'disturbance')\n'''
        changed=patch_worker_native_media(source)
        old=ast.parse(source);new=ast.parse(changed)
        a=next(n for n in old.body if isinstance(n,ast.FunctionDef)and n.name=='original_safety')
        b=next(n for n in new.body if isinstance(n,ast.FunctionDef)and n.name=='original_safety')
        self.assertEqual(ast.dump(a),ast.dump(b));self.assertIn('bind_worker_native_args(args, spec)',changed)
        with self.assertRaisesRegex(ValueError,'MEDIA_EXECUTION_BINDING'):
            bind_args_from_job(SimpleNamespace(),{'execution':{},'physical_contract':{}})

    def test_execution_binding_cycle_excluded_but_physics_change_not_ignored(self):
        p={'mutation':{'distance':.12},'binding':{'execution_sha256':'first'}}
        q=copy.deepcopy(p);q['binding']['execution_sha256']='second'
        self.assertEqual(physical_semantics_sha256(p),physical_semantics_sha256(q))
        q['mutation']['distance']=.11
        self.assertNotEqual(physical_semantics_sha256(p),physical_semantics_sha256(q))

    def test_actual_cpu_video_encoding_and_ffprobe_pts_mapping(self):
        with tempfile.TemporaryDirectory()as tmp:
            full=Path(tmp)/'full.hdf5';video=Path(tmp)/'canonical.mp4';receipt=Path(tmp)/'pts.json'
            fixture(full,'D1')
            encode_video_from_hdf5(full,video,20.,skip=1)
            result=record_video_time_mapping(full,video,receipt)
            self.assertEqual(result['status'],'CANONICAL_VIDEO_PTS_MAPPING_PASS')
            self.assertEqual(result['frames'],19)
            self.assertEqual(result['mapping'][-1]['action_index'],-1)
            self.assertEqual(result['mapping'][0]['source_native_time'],.5)
            self.assertFalse(result['native_clock_equals_video_pts'])


if __name__=='__main__':unittest.main(verbosity=2)
