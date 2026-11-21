Stage: Researcher pipeline documentation update, November 20, 2026 (EST)

Goal: Explain the latest observed RoboCasa disturbance workflow to a reader starting with official data, while preserving the scope of the archived executable examples.

What was done: Read the current core contract and directly relevant Stage B sections, production counts, task coverage, task-first pause record, quota and November 20 task-admission audit through read-only container operations. Recorded a selected-field summary with source hashes. Updated the English README, a new generation guide, four walkthrough introductions, parent screening and dated production status. Retained the historical snapshot.

Key outputs (repository-relative paths): `docs/generation-pipeline.md`, `docs/production-status.md`, `provenance/production-update-20261120.json` and `README.md`.

Main results (with evidence): The selected monitor reports D1/D2/D3/D4 engineering full counts 72/51/26/7, all label-eligible and dataset-accepted counters zero. The task-first record has bulk dispatch disabled. The roster audit reports 26 active task/family pairs, 22 tasks, and no task-level split conflicts within its audit scope. Consult the JSON summary for exact record identities and limitations.

Interpretation and remaining uncertainty: These are operational reports, not independent physical readbacks of 156 fulls. Proposed roster roles differ from runtime admission and quota scopes. Latest production dispatcher/admission code is not packaged by this update. Public-only physical candidate certification and matched portable runtime delivery remain incomplete. Existing frozen-example replay receipts remain historical evidence; real simulation integration tests for this documentation update are NOT_RUN.

Method note: No production files, scheduling, QA, source data or SwanLab settings were changed. No container was created, restarted or deleted. No GPU was used. Source paths in the summary are provenance identifiers, not portable installation defaults.

What could invalidate this: A changed source record, newer admission decision, unresolved per-parent split assignment or failed underlying physical evidence changes the interpretation. The summary is a dated snapshot, not a live status API.

Reproduction command/script and required inputs: In a disposable local Python 3.12 environment, install this checkout with `python -m pip install .`, then run `python -m unittest discover -s analysis_tests`, `rpcl-run --help` and `rpcl-validate-full --help`. Installation succeeded with numpy 2.5.5 and h5py 3.16.0; both existing fixture tests passed. A first invocation using the uninstalled system Python failed on missing package imports/h5py; the installed disposable environment resolved this. Checked 78 local Markdown links/anchors and asserted snapshot totals and pause state. `git diff --check` passed. These checks cover installation, existing fixtures and documentation consistency; they do not constitute a Linux EGL rollout or exercise the optional runner dependencies.

Next stage and applicable authorization: Preserve newer remote README edits, scan the pending files/history for sensitive material, verify the authorized repository is private, push this documentation update to `release/rpcl-analysis`, and read back its remote commit. No new production or scientific-contract changes are authorized by this update.
