# Changelog

## 2026-12-08

The guide now includes four source-traceable intervention animations, a replay timeline, and the verified December 5 dataset snapshot. The recipe browser accepts a task filter. Replica environments can configure the external Python paths and discovery roots, with verification of the frame transform actually imported by the replay worker.

The general replay command lists frozen recipes and writes each validated result under its task and job ID. D1–D4 candidate selection now lives in separate modules, with shared physics, readback and manifest publication. [Replay guide](README.md#quick-start)

EVERT generation, single-recipe reproduction and dataset checks are the active project. The earlier RPCL package, installation metadata, schedulers, tests and receipts remain available together in the [previous repository tree](https://github.com/Sunny-Leyang/rpcl-disturbance-data-construction-pipeline/tree/ac505e66b35923fb659d472c0c984abb6d4adbcf). Six reference files remain under `runtime/` for comparing replay implementations. Use the runtime matching the recipe to regenerate an artifact.
