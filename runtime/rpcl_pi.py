"""Offline PI schema and fixed-endpoint supervision. No physical oracle."""
import math

VERSION = 'rpcl-pi/1.0'
UNKNOWN = -1
K = 8
FAMILIES = ('D1', 'D2', 'D3', 'D4')
REASONS = {'missing_pose', 'contact_coverage', 'timing', 'intent', 'reset',
           'out_of_scope', 'uncalibrated', 'ambiguous', 'missing_evidence'}


def validate(record, frames):
    rows = record['transitions']
    if record['schema_version'] != VERSION or frames < 2 or len(rows) != frames - 1:
        raise ValueError('PI_SCHEMA_OR_LENGTH')
    events = {}
    for event in record['events']:
        key = event['continuity_id']
        onset, resolution = event['onset'], event['resolution']
        censor = event['right_censored_at']
        if (not key or key in events or not 0 <= onset < frames - 1
                or (resolution is not None and not onset <= resolution < frames - 1)
                or (censor is not None and (resolution is not None or not onset <= censor < frames - 1))):
            raise ValueError('PI_EVENT')
        events[key] = event
    for t, row in enumerate(rows):
        value = row['physical_inconsistency_raw']
        if row.get('end_state', UNKNOWN) not in (UNKNOWN, 0, 1):
            raise ValueError('PI_END_STATE')
        if type(value) is not int or value not in (UNKNOWN, 0, 1):
            raise ValueError('PI_VALUE')
        if row['label_evidence_valid'] is not (value != UNKNOWN):
            raise ValueError('PI_VALIDITY')
        if value == UNKNOWN:
            if row['unknown_reason'] not in REASONS:
                raise ValueError('PI_UNKNOWN_REASON')
        elif row['unknown_reason'] is not None or not row['predicate_id'] or not row['provenance']:
            raise ValueError('PI_PROVENANCE')
        if value == 1:
            event = events.get(row['continuity_id'])
            if event is None or t < event['onset'] or (
                    event['resolution'] is not None and t > event['resolution']):
                raise ValueError('PI_CONTINUITY')
    for key, event in events.items():
        onset = rows[event['onset']]
        if onset['physical_inconsistency_raw'] != 1 or onset['continuity_id'] != key:
            raise ValueError('PI_ONSET')
        for field, expected in (('resolution', 0), ('right_censored_at', 1)):
            t = event[field]
            if t is not None and (rows[t].get('end_state') != expected
                                  or rows[t]['continuity_id'] != key
                                  or not rows[t]['label_evidence_valid']):
                raise ValueError('PI_EVENT_END_EVIDENCE')
    return rows


def slice_window(record, frame_start, frame_end):
    rows = validate(record, len(record['transitions']) + 1)
    if not 0 <= frame_start < frame_end - 1 <= len(rows):
        raise ValueError('PI_WINDOW')
    selected = rows[frame_start:frame_end - 1]
    ids = {r['continuity_id'] for r in selected}
    end_row = selected[-1]
    censored = (end_row['continuity_id'] if end_row['label_evidence_valid']
                and end_row.get('end_state') == 1 else None)
    # Event coordinates stay in the full timeline, including across boundaries.
    return {'schema_version': VERSION, 'full_frame_start': frame_start,
            'full_frame_end': frame_end, 'transitions': selected,
            'window_right_censored_continuity_id': censored,
            'events': [e for e in record['events'] if e['continuity_id'] in ids]}


def endpoints(rows, start, end, stride=16, protect=1):
    if not 0 <= start < end <= len(rows) + 1 or stride < 1 or protect < 0:
        raise ValueError('PI_SAMPLING_RANGE')
    regular = set(range(start, end - K, stride))
    positive = [t for t in range(start + K - 1, end - 1)
                if rows[t]['label_evidence_valid'] and rows[t]['physical_inconsistency_raw'] == 1]
    if protect:
        regular.update(t - K + 1 for t in positive[-protect:])
    if protect and not positive:
        negatives = [t for t in range(start + K - 1, end - 1)
                     if rows[t]['label_evidence_valid'] and rows[t]['physical_inconsistency_raw'] == 0]
        if negatives:
            regular.add(negatives[-1] - K + 1)
    return [{'start': s, 'endpoint': s + K - 1,
             'target': rows[s + K - 1]['physical_inconsistency_raw'],
             'eligible': rows[s + K - 1]['label_evidence_valid']} for s in sorted(regular)]


def endpoint_bce(logits, targets, evidence_valid, input_valid, pos_weight=None):
    """PI opt-in loss adapter. None means this head has no supervised endpoint."""
    import torch
    from torch.nn.functional import binary_cross_entropy_with_logits
    if (logits.ndim != 2 or logits.shape[1] != K or
            any(a.shape != logits.shape for a in (targets, evidence_valid, input_valid))):
        raise ValueError('PI_K8_SHAPE')
    keep = evidence_valid[:, -1].bool() & input_valid.bool().all(dim=1)
    if not keep.any():
        return None
    y = targets[keep, -1]
    if not torch.all((y == 0) | (y == 1)):
        raise ValueError('PI_NONBINARY_SUPERVISION')
    return binary_cross_entropy_with_logits(logits[keep, -1], y.to(logits.dtype),
                                            pos_weight=pos_weight)


class TelemetryRecorder:
    """Collect synchronized control observations supplied by a future runtime adapter."""
    fields = ('objects', 'fixtures', 'controller', 'contacts', 'robot', 'reset', 'interaction')

    def __init__(self, clock, coordinate_frames):
        if not clock or not coordinate_frames:
            raise ValueError('TELEMETRY_REFERENCE')
        self.clock = clock
        self.coordinate_frames = coordinate_frames
        self.samples = []

    def append(self, timestamp, **channels):
        if not math.isfinite(timestamp) or (self.samples and timestamp <= self.samples[-1]['time']):
            raise ValueError('TELEMETRY_TIME')
        if set(channels) != set(self.fields):
            raise ValueError('TELEMETRY_CHANNELS')
        # Null means missing. An observed empty contact list is distinct.
        import json
        self.samples.append(json.loads(json.dumps({'time': timestamp, **channels}, allow_nan=False)))

    def snapshot(self):
        return {'clock': self.clock, 'coordinate_frames': self.coordinate_frames,
                'samples': self.samples}
