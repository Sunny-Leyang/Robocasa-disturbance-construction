Isolated CPU diagnosis only. NOT a production deployment.
Muse v2 root-cause language remains an unproven hypothesis. v3 corrects the composite-controller API but did not restore replay fidelity.
Six ep25 source comparisons independently checked: all first exceed .09 at frame74. No GPU Prefix attempted with these changes.
Full frame/controller artifacts: /data/rpcl/rpcl_replay_fidelity_validation_20261124_v1. Original Muse handover is preserved.
Run evidence regression: python -m unittest discover -s diagnostics/muse_replay_fidelity_v1 -p "test*.py"
Independent readback on HPC: verify_real_source_runs.remote.py; outputs use exclusive-create, so a reproduction needs a fresh output version.
