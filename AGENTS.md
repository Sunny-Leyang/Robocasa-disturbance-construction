# Stage B development workflow

Apply the parent research-first instructions and the current versioned scientific contracts.

- This checkout is the isolated private development export. The authorized remote is `https://github.com/Sunny-Leyang/rpcl-disturbance-data-construction-pipeline.git`; the development branch is `dev/stageb-production`.
- After a meaningful validated engineering change, run applicable regressions, commit the change, update `PROGRESS.md` and `CHANGELOG.md` when relevant, scan the pending files and newly reachable history for sensitive/large material, push this development branch and independently verify the remote SHA. Routine in-scope pushes are authorized.
- Never automatically merge into `release/rpcl-analysis`, force-push, change visibility, or push all local branches/tags.
- Preserve the original local worktrees and uncommitted files. See [the archived provenance map](https://github.com/Sunny-Leyang/rpcl-disturbance-data-construction-pipeline/blob/ac505e66b35923fb659d472c0c984abb6d4adbcf/provenance/history-export-20261124.json) for original/export commit mappings and exclusions.
- Keep experimental Source-State Branching distinct from approved Replay. Do not activate a draft scientific contract or weaken gates to obtain a full.
- GitHub synchronization is not HPC deployment. Record actual file hashes, execution evidence and deployment status separately; unknown counts remain UNKNOWN.
- GPU use requires an actual reservation, applicable broker/lock admission and resource verification. Never bypass device restrictions or restart production to make a test pass.
- Raw data, model assets, credentials, host/device configuration, production databases and unsanitized console output do not belong in Git. Do not export complete environment variables.
