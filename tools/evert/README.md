# Verify an EVERT dataset

Count the published Train and Val sequences directly from two EVERT hybrid-v1 manifests. This check requires Python 3.11+ and the two JSON files. It works offline without a simulator, GPU, source videos or Python packages. From the repository root, set `EVERT_ROOT` to the directory containing your manifests.

```sh
python3 tools/evert/manifest_summary.py "$EVERT_ROOT/train_manifest.json" "$EVERT_ROOT/val_manifest.json"
python3 -B -m unittest discover -s tools/evert -p test_manifest_summary.py
```

The report includes manifest byte hashes, row counts by Family and Task, unique official Parent IDs per split and globally, shared IDs across splits, and repeated recipe, episode, artifact-path or recorded artifact-hash values within splits. Reusing a Parent in one split may produce multiple distinct recipes. The script checks both digests again at the end. For a definitive production snapshot, supply two manifests from the same completed publication. Counts establish publication membership. For checks on the underlying artifacts, see [Inspect the underlying trajectories](#inspect-the-underlying-trajectories).

### Reproduce the December 5 manifest counts

Pass the archived JSON summary with `--compare` to verify the identities of the two input files alongside the aggregated counts. Copies named `source_train_manifest.json` and `source_val_manifest.json` can be supplied directly. The output is JSON. Exit status 0 indicates matching identities and counts, 1 indicates a discrepancy or a manifest membership issue, and 2 indicates an input the script could not process.

```sh
python3 tools/evert/manifest_summary.py "$EVERT_ROOT/train_manifest.json" "$EVERT_ROOT/val_manifest.json" \
  --compare docs/evert-v2/evidence/2026-12-05/quality_summary.selected.json
```

The archived pair contains 1,958 Train and 400 Val sequences spanning 24 Tasks and 1,628 official Parents. A newer release can legitimately have different hashes and counts. The [dated evidence](../../docs/evert-v2/evidence/2026-12-05/README.md) provides the original audit records.

### Inspect the underlying trajectories

The independent December 5 auditor reads HDF5 state/label arrays, physical readback receipts, the declared Train/Val ownership, official Parquet source and camera timestamps, generated dual-view media and production provenance. Point `EVERT_ROOT` at a complete dataset snapshot containing both manifests, `TASK_SPLIT.json`, `PRODUCTION_RELEASE.json` and `BATCH_STATUS.json`. The auditor reads those release and status records even for a completed dataset. It also resolves the original source files, generated suffixes and readback receipts at their recorded paths. For a single job output with two manifests, use the manifest summary above. The auditor SHA256 is recorded in [provenance.json](../../docs/evert-v2/evidence/2026-12-05/provenance.json).

```sh
python3 -m venv .venv-evert-audit
. .venv-evert-audit/bin/activate
python -m pip install av h5py numpy pyarrow
python tools/evert/audit_v2.py --root "$EVERT_ROOT" --readers 1 --out "$AUDIT_OUTPUT"
```

Set `AUDIT_OUTPUT` to a new path outside the dataset. The dependency names above reflect the imports; the historical Python dependency lock has not been recovered. The default audit spot-checks one complete HDF5 byte hash per Task. Use `--all-hdf5-hashes` for full HDF5 digest coverage. Inspect `quality_summary.json` and `sample_findings.csv`, including the before/after manifest hashes, exclusion count, number of numeric rows checked and access-related REVIEW entries. A successful script exit indicates report generation. Physical trajectory review, the training objective and the evaluation sampler each need their own evidence.
