"""CPU-only restrictive Q9 gates. Never grants physics, factory or release approval.

The supplied Q9 map is a pinned offline proposal until remote reconciliation.
Preserve original queue and Ledger; use a separate rejection side table.
"""
import hashlib
import json
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / 'Q9_OWNERS.v1.json'


def owners():
    raw = MANIFEST.read_bytes()
    if hashlib.sha256(raw).hexdigest() != 'f33024109dcc581fb58cef0631f2a861acea7ac8556bd421f48069d55ebbace5':
        raise ValueError('Q9_OWNER_MANIFEST_CHANGED')
    doc = json.loads(raw)
    rows = doc['rows']
    if doc['schema'] != 'RPCL_Q9_UNIQUE_TASK_OWNERS/1' or len(rows) != 24:
        raise ValueError('Q9_INVALID_MANIFEST')
    result = {}
    for row in rows:
        task, family, split = (row[k] for k in ('task', 'family', 'split'))
        if task in result or family not in ('D1', 'D2', 'D3', 'D4') or split not in ('TRAIN', 'VAL'):
            raise ValueError('Q9_DUPLICATE_OR_INVALID_OWNER')
        result[task] = (family, split)
    for family in ('D1', 'D2', 'D3', 'D4'):
        if sum(v == (family, 'TRAIN') for v in result.values()) != 5 or sum(v == (family, 'VAL') for v in result.values()) != 1:
            raise ValueError('Q9_NOT_FIVE_TRAIN_ONE_VAL')
    if result.get('StackBowlsCabinet') != ('D4', 'TRAIN'):
        raise ValueError('Q9_STACK_OWNER_CHANGED')
    return result


def identity(row):
    row = dict(row)  # sqlite3.Row has no .get(): never silently ignore its split.
    tasks = {row[k] for k in ('task', 'task_name', 'source_task') if row.get(k) is not None}
    families = {row[k] for k in ('family', 'disturbance_type') if row.get(k) is not None}
    if len(tasks) != 1 or len(families) != 1:
        raise ValueError('Q9_AMBIGUOUS_IDENTITY')
    task, family = next(iter(tasks)), next(iter(families))
    expected = owners().get(task)
    if expected is None:
        raise ValueError('Q9_UNKNOWN_TASK:' + str(task))
    if expected[0] != family:
        raise ValueError('Q9_FAMILY_CONFLICT:' + task + ':' + str(family) + '!=' + expected[0])
    for key in ('split', 'task_split', 'assigned_split'):
        if key in row:
            split = str(row[key]).upper().removeprefix('PROPOSED_')
            if split != expected[1]:
                raise ValueError('Q9_SPLIT_CONFLICT:' + task + ':' + str(row[key]))
    return family, task, expected[1]


def require_frozen(row, path, digest):
    expected = identity(row)
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError('Q9_FROZEN_SHA_CHANGED')
    spec = json.loads(raw)
    if identity(spec) != expected:
        raise ValueError('Q9_FROZEN_IDENTITY_CONFLICT')
    for keys in (('episode', 'source_episode'), ('event',)):
        left = [dict(row)[k] for k in keys if k in dict(row)]
        right = [spec[k] for k in keys if k in spec]
        if left and right and (len(set(left + right)) != 1):
            raise ValueError('Q9_FROZEN_PARENT_EVENT_CONFLICT')
    return spec


def rejected(db, row, reason, boundary):
    """Append separate quarantine evidence; never update candidate or Ledger rows."""
    db.execute('''CREATE TABLE IF NOT EXISTS q9_quarantine_v1 (
        fingerprint TEXT PRIMARY KEY, observed REAL NOT NULL,
        boundary TEXT NOT NULL, reason TEXT NOT NULL, original_row TEXT NOT NULL)''')
    payload = json.dumps(dict(row), sort_keys=True, default=str)
    key = hashlib.sha256((boundary + reason + payload).encode()).hexdigest()
    db.execute('INSERT OR IGNORE INTO q9_quarantine_v1 VALUES (?,?,?,?,?)',
               (key, time.time(), boundary, reason, payload))
    db.commit()


def legacy_or_probe(row):
    values = [str(row.get(k, '')).upper() for k in
              ('scope', 'status', 'identity', 'quota_status', 'quota_class', 'admission_status', 'classification')]
    return any(any(token in value for token in ('LEGACY', 'SHADOW', 'PROBE')) for value in values)


def historical_completed(index, approved):
    """Conservative scheduling stop set, NOT current-contract coverage approval.

    Both existing Task approval and indexed non-legacy physical/readback evidence
    are required. Missing native media/labels never manufactures a new approval.
    """
    done = set()
    for row in index['samples']:
        if legacy_or_probe(row) or row.get('engineering') != 'AUTO_ENGINEERING_PASS':
            continue
        try:
            family, task, split = identity(row)
        except ValueError:
            continue
        if split != 'TRAIN' or task not in approved.get(family, {}):
            continue
        required = ('execution_id', 'parent_source_id', 'full_sha256', 'readback_sha256', 'physical_payload_sha256')
        if all(row.get(k) for k in required) and row.get('exact_duplicate_executions') == []:
            done.add((family, task))
    return done


def filter_candidates(db, rows, completed):
    keep = []
    for original in rows:
        row = dict(original)
        try:
            family, task, _ = identity(row)
            if (family, task) in completed:
                raise ValueError('Q9_COMPLETED_TASK_ROUTINE_REFILL_PAUSED')
        except ValueError as error:
            rejected(db, row, str(error), 'GPU_SELECTION')
            continue
        keep.append(original)
    return keep


def require_publication(candidate, split_assignments, index):
    """Ownership gate immediately before existing independent publication checks.

    It does not replace native256 media, original Full/readback/dedup, scientific
    Val admission, or accepted-set contracts. No inferred Probe promotion.
    """
    family, task, split = identity(candidate)
    if str(split_assignments.get(task, '')).upper() != split:
        raise ValueError('Q9_GLOBAL_SPLIT_NOT_ASSIGNED:' + task)
    pin = candidate.get('source_pin_draft', {})
    if (pin.get('domain'), pin.get('kind'), pin.get('task')) != ('pretrain', 'composite', task):
        raise ValueError('Q9_OFFICIAL_COMPOSITE_SOURCE_REQUIRED')
    parent = candidate.get('parent_source_id')
    if not isinstance(parent, str) or len(parent) != 64 or any(c not in '0123456789abcdef' for c in parent):
        raise ValueError('Q9_CANONICAL_PARENT_REQUIRED')
    for row in index['samples']:
        if row.get('parent_source_id') == parent:
            old_task = row.get('source_task', row.get('task'))
            if old_task != task:
                raise ValueError('Q9_PARENT_TASK_CONFLICT')
            old_split = row.get('task_split', row.get('assigned_split'))
            if old_split is not None and str(old_split).upper() != split:
                raise ValueError('Q9_PARENT_SPLIT_CONFLICT')
    return family, task, split


def coverage_receipt(row):
    """Interpret explicit versioned admission only, never old Full totals."""
    identity(row)
    if legacy_or_probe(row):
        return False
    return (row.get('schema') == 'RPCL_Q9_TASK_COVERAGE_ADMISSION/1'
            and row.get('engineering_full_pass') is True
            and row.get('task_coverage_complete') is True
            and row.get('admission_contract_verified') is True
            and row.get('independent_readback_verified') is True
            and row.get('physical_dedup_verified') is True
            and row.get('source_fidelity_verified') is True
            and row.get('native256_media_verified') is True
            and bool(row.get('evidence_manifest_sha256')))
