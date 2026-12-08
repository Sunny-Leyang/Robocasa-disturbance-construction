# EVERT v2 generation record

**The latest independently verified snapshot contains 2,358 of 2,400 target sequences (98.25%).** The audit read both manifests from 00:03 to 00:07 UTC on December 6, 2026 (19:03–19:07 EST on December 5). Both manifest digests were stable throughout that scan. The audit captured a batch status of `RUNNING_PARALLEL` at 00:07:45 UTC, dated in the full source summary identified by the provenance digest. A December 8 read-only status check stopped at DNS resolution before SSH authentication. The current worker state and final sequence count are unknown. [Archived audit results](evidence/2026-12-05/quality_summary.selected.json) · [Manifest digests](evidence/2026-12-05/provenance.json)

| Family | Train sequences | Val sequences | Total | Target |
| --- | ---: | ---: | ---: | ---: |
| D1 | 458 | 100 | 558 | 600 |
| D2 | 500 | 100 | 600 | 600 |
| D3 | 500 | 100 | 600 | 600 |
| D4 | 500 | 100 | 600 | 600 |
| **All** | **1,958** | **400** | **2,358** | **2,400** |

**All 24 Tasks had samples.** Recounting the hash-matched manifests on December 8 yielded 20 Train Tasks and 4 Val Tasks, with 1,331 and 297 distinct official Parents respectively. The Train and Val sets shared zero Task names, Parent IDs, recipe keys, episode IDs or recorded artifact digests. LoadFridgeFifo contained 58 Train sequences. Each of the other 23 Tasks contained 100. The latest admission timestamp among those rows was 22:45:31 UTC on December 5. [QA snapshot](2026-12-05-quality-snapshot.md)

**The historical integrity audit checked the numeric arrays and official time alignment in all 2,358 records.** It also verified 3,256 source video time axes and recalculated the complete HDF5 byte digest for one sample per Task (24 files). It reported zero confirmed errors and zero recommended exclusions. Seven findings were marked for review in that audit. The accompanying label statistics refer to the generator's visible-change supervision. [Evidence and scope](evidence/2026-12-05/README.md) · [Sample findings](evidence/2026-12-05/sample_findings.sanitized.csv)
