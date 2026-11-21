# Production status

## Later handoff supplement

The supplied November 20 handoff preserves the 156 formal full records and separately reports 10 VAL_PROBE and 54 LEGACY_VALID records, with zero new external executions or formal full increment during preparation. Latest per-family examples and their catalog/readback scope are in the [GPU handoff guide](gpu-handoff.md). These categories are not interchangeable with this monitor's engineering, QA or training-eligibility counters.

Its two exported D3 jobs are Static-only with unassigned splits. The later GPU probe reports device-open EPERM, and offline inspection of the supplied ZIP found index/model-binding defects. See the [review evidence](../provenance/handoff-review-20261120.json). No new live hardware check or physical rerun was performed in this repository update. The monitor snapshot below is retained unchanged.


## November 20, 2026 update (EST)

Read-only observation captured at `2026-11-21T02:43:06.469906+00:00`; monitor heartbeat `2026-11-21T02:42:46.975714+00:00`. The [sanitized evidence summary](../provenance/production-update-20261120.json) pins the monitor, coverage, quota, task-first mode, current core contract and roster audit with SHA-256 hashes. These are reported operational counts, not a new independent validation of every underlying full.

| Family | Completed fulls | Automated engineering passes | Human QA passes | Label-eligible | Dataset-accepted | Distinct parents within family | Successful tasks in coverage report |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| D1 | 72 | 72 | 1 | 0 | 0 | 72 | 5 |
| D2 | 51 | 51 | 4 | 0 | 0 | 51 | 5 |
| D3 | 26 | 26 | 1 | 0 | 0 | 26 | 4 |
| D4 | 7 | 7 | 1 | 0 | 0 | 7 | 2 |

The monitor reports **156 fulls and 156 engineering passes** in total. Parent counts are per family and must not be summed as globally distinct parents. Human QA, label eligibility and dataset acceptance remain separate dimensions. The coverage report defines a successful task as having a published engineering full with independent readback, unique by family and physical content.

Production is in **TASK_FIRST** mode with **bulk dispatch disabled**. The feeder reports `STOPPED_BY_OPERATOR`. The configured target is 2,400 unique engineering fulls, 600 per family, with 100 per task/family slot and six planned slots per family. These are configured goals. They do not imply that all planned pairs are admitted or that sampling should restart. The task-first qualification sampling budget is up to five distinct full parents per target.

The November 20 roster audit lists 26 active task/family pairs over 22 tasks (18 proposed train and 4 proposed validation tasks). Its proposed roster differs from the runtime's approved/pending task lists. See the [generation pipeline](generation-pipeline.md#2-admit-a-taskfamily-pair) before interpreting those lists. The roster audit reports no task-level split conflicts but explicitly does not physically revalidate its claimed fulls or inspect every derived parent split.

The coverage reader also records one unreadable D2 static-result JSON (`JSONDecodeError`), identified in the evidence summary. Static/prefix counters from different monitor scopes are not a single funnel with a common denominator: for example D4 reports zero `static_pass` in monitor counts while the coverage reader reports positive static evidence. Do not infer a stage pass rate from these aggregates. An empty eligible queue means no eligible entries in the observed queues, not task-wide physical impossibility or exhausted official data.

This update changed documentation only. No new rollout, QA decision, label acceptance, dispatcher setting or SwanLab configuration was produced. Prior isolated replay evidence remains in [fresh-ledger verification](../provenance/fresh-ledger-queue.json) and [single-family verification](../provenance/single-family-queue.json).

## Historical snapshot: November 14, 2026

Snapshot captured November 14, 2026 at 16:18:17 EST (21:18:17 UTC). Counts come from the production monitor's `counts` fields. This page records a point-in-time snapshot.

| Family | Completed fulls | Automated engineering passes | Human QA passes | Label-eligible | Dataset-accepted | Distinct parents |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| D1 | 23 | 23 | 1 | 0 | 0 | 23 |
| D3 | 9 | 9 | 1 | 0 | 0 | 9 |
| D4 | 6 | 6 | 1 | 0 | 0 | 6 |

D3 recorded 45 static-gate rejections. D4 recorded 12 static-gate rejections, 9 task-fidelity failures, and 8 visibility failures. These counts correspond to the monitor's failure categories.

The dispatch snapshot listed D1 KettleBoiling episode 54, event 200, at the source stage. It remained outside the completed count at the time of the check.

Production source is `resident_v1/monitor.json` (`heartbeat` 1794691097.4546986) and the adjacent `dispatch.json` under the private production root. For the independent replay of the representative jobs, see the [empty-ledger verification](../provenance/fresh-ledger-queue.json).
