"""Rebuild small archival derivatives; reads preserved audit files, never runs production."""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(source, output):
    snapshot = source / 'snapshot_verified_20261205'
    summary_path = snapshot / 'quality_summary.json'
    summary = json.loads(summary_path.read_text())
    label_path = source / 'label_audit_20261205/LABEL_SCAN.v1.json'
    files = {
        'quality_summary.json': summary_path,
        'sample_findings.csv': snapshot / 'sample_findings.csv',
        'QA_REPORT.md': snapshot / 'QA_REPORT.md',
        'HYBRID_LOADER_READBACK_HPC.log': snapshot / 'HYBRID_LOADER_READBACK_HPC.log',
        'LABEL_SCAN.v1.json': label_path,
        'LABEL_QA.md': source / 'label_audit_20261205/LABEL_QA.md',
        'audit_v2.py': source / 'audit_v2.py',
        'publication_receipt.v3.log': source / 'swanlab/publication_receipt.v3.log',
    }
    assert digest(files['audit_v2.py']) == summary['audit_sha256']
    for split in ('train', 'val'):
        path = snapshot / f'source_{split}_manifest.json'
        files[path.name] = path
        assert digest(path) == summary['manifests'][split]['sha256']
    assert digest(label_path) == summary['independent_label_census']['sha256']
    fields = ('audit_version', 'audit_sha256', 'schema', 'started_utc', 'finished_utc',
              'task_split_sha256', 'metrics', 'labels', 'by_split', 'eligibility_assessment',
              'finding_counts_including_visual')
    derived = {key: summary[key] for key in fields}
    derived['manifests'] = {split: {key: summary['manifests'][split][key]
                                    for key in ('sha256', 'count', 'by_family', 'by_task')}
                            for split in ('train', 'val')}
    derived['loader_anchor_label_census'] = summary['independent_label_census']['counts']
    derived['archive_scope'] = 'Selected fields from preserved Dec 5 audit; no new dataset audit or model forward.'
    rows = list(csv.DictReader(files['sample_findings.csv'].open()))
    assert len(rows) == 33
    counts = {level: sum(row['severity'] == level for row in rows)
              for level in ('ERROR', 'REVIEW', 'ACCEPTABLE')}
    assert counts == summary['finding_counts_including_visual']
    # Drop absolute sample paths and unavailable image asset references.
    columns = ('severity', 'split', 'family', 'task', 'episode_id', 'parent', 'code', 'evidence')
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=columns, lineterminator='\n')
    writer.writeheader()
    writer.writerows({key: row[key] for key in columns} for row in rows)
    loader_lines = files['HYBRID_LOADER_READBACK_HPC.log'].read_text().splitlines()
    loader = {'loader_sha256': loader_lines[0].split()[1],
              'cases': [json.loads(line) for line in loader_lines[1:] if line.strip()],
              'scope': 'Archived CPU readback; not a model forward or sampler acceptance.'}
    assert len(loader['cases']) == 8
    assert all(row['both_views'] == 'readback_pass' and row['verification_valid_count'] == 0
               for row in loader['cases'])
    outputs = {
        'quality_summary.selected.json': json.dumps(derived, ensure_ascii=False, indent=2) + '\n',
        'sample_findings.sanitized.csv': stream.getvalue(),
        'loader_readback.json': json.dumps(loader, ensure_ascii=False, indent=2) + '\n',
    }
    provenance = {
        'source_sha256': {name: digest(path) for name, path in files.items()},
        'derivative_sha256': {name: hashlib.sha256(value.encode()).hexdigest()
                              for name, value in outputs.items()},
        'transform': 'Selected summary fields; CSV drops path/observation_assets; loader log parsed to JSON.',
        'omitted': 'Raw datasets, manifests, video, third-party source, operational logs and host paths.',
        'verification': 'Local artifact readback and hash checks only; preserved reports are not a new audit.',
    }
    outputs['provenance.json'] = json.dumps(provenance, ensure_ascii=False, indent=2) + '\n'
    output.mkdir(parents=True, exist_ok=True)
    for name, value in outputs.items():
        (output / name).write_text(value)
    print(json.dumps({'files': list(outputs), 'findings': counts,
                      'loader_cases': len(loader['cases'])}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True, help='Preserved evert_v2_quality directory')
    parser.add_argument('--output', type=Path, required=True, help='New derivative output directory')
    args = parser.parse_args()
    build(args.source, args.output)
