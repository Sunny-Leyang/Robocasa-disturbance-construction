#!/usr/bin/env python3
"""Inspect handoff ZIP metadata without extracting files or executing bundled code.

Exit 0: the checked metadata bindings match. Exit 2: packaging blockers found.
Neither result grants GPU access or establishes physical validity.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import zipfile


def audit(path):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    with zipfile.ZipFile(path) as bundle:
        names = bundle.namelist()
        if len(names) != len(set(names)) or any(
            PurePosixPath(n).is_absolute() or '..' in PurePosixPath(n).parts for n in names
        ):
            raise ValueError('UNSAFE_OR_DUPLICATE_ARCHIVE_MEMBER')
        if bundle.testzip() is not None:
            raise ValueError('ARCHIVE_CRC_FAILED')
        issues = []
        matched = 0
        lines = bundle.read('FROZEN_DEPENDENCIES_SMALL.sha256').decode().splitlines()
        for line in lines:
            expected, source = line.split(None, 1)
            member = 'source/' + source.lstrip('/')
            if member in names and hashlib.sha256(bundle.read(member)).hexdigest() == expected:
                matched += 1
            else:
                issues.append({'kind': 'SMALL_DEPENDENCY_MISSING_OR_CHANGED', 'member': member})
        index = json.loads(bundle.read('READY_FOR_GPU.v1.json'))
        if isinstance(index, list):
            jobs = index
            issues.append({'kind': 'COORDINATOR_INDEX_SHAPE_MISMATCH',
                           'detail': 'Archived exchange.rows requires an object with jobs; this export is an array.'})
        else:
            jobs = [json.loads(bundle.read('jobs/' + row['job_id'] + '/READY_FOR_GPU.json'))
                    for row in index['jobs']]
        summaries = []
        for job in jobs:
            job_id = job['job_id']
            if len(job_id) != 64 or any(c not in '0123456789abcdef' for c in job_id):
                raise ValueError('INVALID_JOB_ID')
            prefix = 'jobs/' + job_id + '/'
            raw = bundle.read(prefix + 'READY_FOR_GPU.json')
            model = json.loads(bundle.read(prefix + 'MODEL_INPUTS.v1.json'))
            actual = hashlib.sha256(raw).hexdigest()
            if json.loads(raw) != job:
                issues.append({'kind': 'INDEX_JOB_CONTENT_MISMATCH', 'job_id': job_id})
            if model['job_id'] != job_id or model['job_manifest_sha256'] != actual:
                issues.append({'kind': 'MODEL_JOB_BINDING_MISMATCH', 'job_id': job_id,
                               'actual_job_sha256': actual,
                               'model_expected_job_sha256': model['job_manifest_sha256']})
            summaries.append({k: job[k] for k in
                              ['job_id', 'family', 'task', 'episode', 'event', 'ready_stage', 'split']})
        return {'archive_sha256': digest, 'members': len(names), 'crc': 'PASS',
                'small_dependencies_listed': len(lines), 'small_dependencies_matching': matched,
                'jobs': summaries, 'issues': issues,
                'status': 'BLOCKED_PACKAGE_BINDINGS' if issues else 'CHECKED_METADATA_BINDINGS_MATCH',
                'external_source_assets_and_runtime': 'NOT_CHECKED',
                'gpu_execution': 'NOT_RUN', 'formal_ledger_writes': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path)
    args = parser.parse_args()
    report = audit(args.bundle)
    print(json.dumps(report, indent=2))
    return 2 if report['issues'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
