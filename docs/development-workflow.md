# Private Stage B development and deployment records

Development takes place on `dev/stageb-production` in the existing private repository. `release/rpcl-analysis` retains its prior history and is not automatically merged or advanced by this workflow.

The source worktree was `audits/rpcl_muse_recovery_20261123_v1/code`, at original commit `8fe00e8a6335fe5410a735d01744524d5e41a19c`. Its Git common directory belongs to the original release-source repository. The new checkout is an independent clone, not a modification of that worktree or its uncommitted files.

The source branch contained raw HPC configuration, private operational launch wrappers and extracted runtime/source inspection output. The development export excludes these paths at every newly exported commit. It preserves exact identities for unchanged early commits and maps the remaining commits without modifying the originals. [History mapping and per-path exclusions](../provenance/history-export-20261124.json) record every source/export identity and excluded file version SHA. Only the sanitized branch ancestry is pushed; the original local refs are not published.

After each meaningful engineering repair:

1. Run the relevant regressions against the development checkout. Separate fixture tests, real-source analysis, simulation, independent readback and physical acceptance.
2. Preserve failed attempts and source evidence. Keep experimental execution modes separate from approved production gates.
3. Commit validated changes and update [PROGRESS](../PROGRESS.md) and [CHANGELOG](../CHANGELOG.md) when the milestone or status changes.
4. Scan newly tracked files and all newly reachable Git blobs, including deleted or superseded versions. `.gitignore` does not remove a committed object.
5. Verify the remote repository is still private; normally push only `dev/stageb-production`, without force, and compare `git rev-parse HEAD` with `git ls-remote origin refs/heads/dev/stageb-production`.
6. If an authorized deployment occurs, record its actual module hashes, broker/resource identity and execution receipts. A push alone makes no deployment claim.

The latest [HPC observation](../provenance/hpc-status-20261124.json) records selected status fields and 189 configured component hashes. It is a dated read-only observation. The deployed runtime is a mixed versioned file snapshot, not a verified checkout of the development HEAD. Module-level local matches are listed where observed; matching one helper does not establish deployment of the whole branch.

The historical `configs/stageb_800_targets.v1.json` is retained with its original `PREPARED_NOT_ACTIVATED` status. The current user objective is **600 per family, 2,400 total and 24 unique Q9 tasks**. Do not activate the historical target proposal or rewrite its evidence. Tracking these targets does not authorize training: final dataset completion/acceptance and the existing supervision, pairing, mask, media and loader gates remain required.

## Regression environment

Use a checkout-local environment; do not upgrade the production environment:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install '.[runner,test]'
PYTHONPATH=runtime .venv/bin/python -m unittest discover -s runtime -p 'test*.py'
PYTHONPATH=runtime .venv/bin/python -m unittest discover -s analysis_tests
PYTHONPATH=workflow_speed_v4 .venv/bin/python -m unittest discover -s workflow_speed_v4 -p 'test*.py'
PYTHONPATH=runtime:diagnostics/source_state_branch_v1 .venv/bin/python -m unittest discover -s diagnostics/source_state_branch_v1 -p 'test*.py'
```

The media time-mapping test additionally requires the `ffprobe` executable on PATH. The `test` extra supplies pinned MuJoCo distribution metadata; these fake-render fixtures do not create a MuJoCo simulation. The latest local environment lacked ffprobe, so that one test remained infrastructure-blocked locally. The full 29-test analysis suite was separately run with ffprobe in an isolated copied-source CPU directory on HPC; consult its recorded result rather than inferring a GPU/full pass.
