# Engineering changelog

## 2026-12-08 · EVERT v2 research release candidate

Added the archived generator, offline checks, isolated recipe walkthrough and manifest comparison. The [earlier RPCL guide](docs/historical-rpcl-guide.md) retains the previous installation and reproduction instructions.

## 2026-11-24 — Branch provenance follow-up and GPU diagnosis

- Added a standalone experimental suffix-window gate preserving existing clock/stage/subtask checks and rejecting cross-seam/mixed-execution context. Seven new tests plus four restore tests passed. It grants no full/labels/release and is not deployed.
- GPU0 NVML query passed in an isolated standard-runtime container, which was confirmed removed. Production was not restarted. No EGL/CUDA/full claim; original production device access and production-mode contract remain blockers.

## 2026-11-24 — Private Stage B development export and progress tracking

- Created an isolated sanitized history export for `dev/stageb-production`, preserving the existing release ancestry. Fourteen source commits are mapped; three keep their exact identities. Raw HPC configuration, operational remote wrappers and console/source-inspection dumps are excluded at every exported revision.
- Added root progress/deployment tracking, development workflow instructions and broader data/credential/database ignore patterns. Git synchronization does not deploy any runtime.
- Read-only HPC observation: 163 reported engineering fulls, 15/24 formal Q9 task coverage, zero formal validation-task coverage, and GPU device access still denied. Successful-injection and complete independent-readback totals remain UNKNOWN where not separately reconciled.

## 2026-11-24 — Clean-checkout validation dependencies

- Reproduced external Q9-path and missing installed native-media module failures in the isolated checkout. Bundled the exact already-pinned project Q9 guard/manifest and completed v3/media module packaging; both original Q9 SHA checks remain unchanged.
- Added an explicit MuJoCo 3.3.1 test extra. Runtime, workflow and diagnostic regressions are recorded separately from the ffprobe-dependent CPU media suite; no production dependencies were upgraded.

## Imported engineering milestones — original commit identities

- `8fe00e8`: isolated Source-State Branch restoration and short CPU intervention proof. Existing HPC evidence reports four helper regressions and seven independent diagnostic readbacks; this is not an approved branching production contract or a new full.
- `ca06b31`, `c259194`, `63d1e8f`: bounded recorded-source replay diagnosis, collection-start repair and preservation of rejected source-fidelity cases. Preserve failures rather than altering the 0.09 gate.
- `e872ce3`, `12119f6`: bind Restock Prefix to Static/Q9 identity and reject stopped or source-drifted proofs before Full.
- `1ad9407`: preserve frozen D1 events and verify the selected single-door D4 source joint.
- `0334f55`: separate independent acceptance from engineering evidence and require evidence-bound canonical supervision targets.

See the history mapping for each corresponding exported commit. Latest regression results are recorded in the synchronization validation receipt; fixture passes do not establish a new physically accepted sample.
