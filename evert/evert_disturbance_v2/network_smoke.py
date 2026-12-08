"""Read the real generated examples and run one EVERT gradient check; no training run."""
from pathlib import Path
from dataclasses import replace
import argparse
import gc
import json
import os
import sys
import time

sys.path.insert(0,'/home/keymanip')
import torch
from torch.utils.data import DataLoader,Subset
from rpcl_v1.config import load_config
from rpcl_v1.data import RPCLWindowDataset
from rpcl_v1.checkpoint import load_checkpoint,load_model_state
from rpcl_v1.models.rpcl import RPCL
from rpcl_v1.types import input_from_batch
from rpcl_v1.losses import StageBSupervisedLoss

from .common import SCHEMA,DEFAULT_ROOT,atomic


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=DEFAULT_ROOT)
    parser.add_argument('--device',default='cuda:0')
    args=parser.parse_args();torch.set_num_threads(2)
    config=load_config('/workspace/experiments/verification_bench/configs/dual_view/stage_b.yaml')
    config=replace(config,model=replace(config.model,embodied_state_dim=26,
        optical_flow=replace(config.model.optical_flow,pair_batch_size=2)),
        data=replace(config.data,stride=1,window_boundary_key=None,exclude_subtask_patterns=(),
            verification_positive_windows_per_segment=0,disturbance_positive_windows_per_segment=0),
        stage_b=replace(config.stage_b,lambda_disturbance=1.,lambda_verification=0.))
    results=[];selected=None
    diagnostic=args.root/'network_diagnostics';diagnostic.mkdir(exist_ok=True)
    validation=json.loads((args.root/'VALIDATION.json').read_text())
    selected_paths=[Path(row['path']) for row in validation.get('latest_strict_pilots',{}).values()]
    if len(selected_paths)!=4:raise ValueError('Four strict latest pilot artifacts must pass readback first')
    for path in sorted(selected_paths):
        import h5py
        with h5py.File(path) as h:meta=json.loads(h['metadata_json'][()])
        family=meta['family'];entry=dict(hdf5_path=str(path),episode_id=family,generated_disturbance_schema=SCHEMA)
        manifest=diagnostic/(family+'_manifest.json');atomic(manifest,dict(sequences=[entry],diagnostic_only=True))
        dataset=RPCLWindowDataset(manifest,config,require_labels=False)
        target=meta['onset']['visible_fused']['transition']
        i=next(i for i,w in enumerate(dataset.windows) if w.end-1==target)
        sample=dataset[i]
        assert sample['disturbance_target'][-1].item()==1.
        assert sample['disturbance_supervision_valid'][-1] and not sample['verification_supervision_valid'].any()
        assert sample['valid_mask'].all()
        assert sample['rgb'].shape==sample['wrist_rgb'].shape==(9,3,368,640)
        assert sample['embodied_state'].shape==(8,26)
        results.append(dict(family=family,window_start=dataset.windows[i].start,window_end=dataset.windows[i].end,
            agent_shape=list(sample['rgb'].shape),wrist_shape=list(sample['wrist_rgb'].shape),
            embodied_shape=list(sample['embodied_state'].shape),onset_endpoint_label=float(sample['disturbance_target'][-1]),
            verification_labels_masked=True,continuous_real_history=True))
        if selected is None:selected=(manifest,i)
        dataset.close()
    device=torch.device(args.device)
    if device.type=='cuda':torch.cuda.set_per_process_memory_fraction(6*1024**3/torch.cuda.get_device_properties(device).total_memory,device)
    started=time.monotonic();model=RPCL(config).to(device)
    checkpoint=load_checkpoint('/data/rpcl/dual_view/stage_a_atomic37_agent_wrist_v1/stage_a_best.pt')
    missing,unexpected=load_model_state(model,checkpoint,strict=False)
    assert not unexpected
    del checkpoint
    dataset=RPCLWindowDataset(selected[0],config,require_labels=False)
    batch=next(iter(DataLoader(Subset(dataset,[selected[1]]),batch_size=1,num_workers=0)))
    batch={k:v.to(device) if torch.is_tensor(v) else v for k,v in batch.items()}
    model.train()
    with torch.autocast(device_type=device.type,dtype=torch.float16,enabled=device.type=='cuda'):
        output=model(input_from_batch(batch))
        mask=torch.zeros_like(batch['valid_mask']);mask[:,-1]=True
        criterion=StageBSupervisedLoss(lambda_disturbance=1.,lambda_verification=0.)
        loss=criterion(output.logits_disturbance,output.logits_verification,
            batch['disturbance_target'],batch['verification_target'],
            verification_valid_mask=batch['verification_supervision_valid'],
            disturbance_valid_mask=mask & batch['disturbance_supervision_valid'],
            disturbance_loss_mode='last',allow_empty_supervision=True)
    loss.total.backward()
    assert torch.isfinite(loss.total) and loss.verification.item()==0.
    assert any(p.grad is not None and p.grad.abs().sum()>0 for p in model.disturbance_head.parameters())
    report=dict(real_data_examples=results,real_stage_a_best_loaded=True,
        one_batch_disturbance_gradient='PASS',unlabeled_verification_loss=float(loss.verification),
        gradient_check_seconds=time.monotonic()-started,device=str(device),
        note='FORMAT/GRADIENT CHECK ONLY, NO MODEL TRAINING RUN OR PERFORMANCE METRIC')
    atomic(args.root/'NETWORK_SMOKE.json',report);print(json.dumps(report,indent=2))
    dataset.close()


if __name__=='__main__':main()
