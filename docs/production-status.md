# Production status

Snapshot captured November 14, 2026 at 16:18:17 EST (21:18:17 UTC). Counts come from the production monitor's `counts` fields. This page records a point-in-time snapshot.

| Family | Completed fulls | Automated engineering passes | Human QA passes | Label-eligible | Dataset-accepted | Distinct parents |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| D1 | 23 | 23 | 1 | 0 | 0 | 23 |
| D3 | 9 | 9 | 1 | 0 | 0 | 9 |
| D4 | 6 | 6 | 1 | 0 | 0 | 6 |

D3 recorded 45 static-gate rejections. D4 recorded 12 static-gate rejections, 9 task-fidelity failures, and 8 visibility failures. These counts correspond to the monitor's failure categories.

The dispatch snapshot listed D1 KettleBoiling episode 54, event 200, at the source stage. It remained outside the completed count at the time of the check.

Production source is `resident_v1/monitor.json` (`heartbeat` 1794691097.4546986) and the adjacent `dispatch.json` under the private production root. For the independent replay of the representative jobs, see the [empty-ledger verification](../provenance/fresh-ledger-queue.json).
