"""Fail-closed checks on realized training windows, never label construction.

All arrays describe frames. A window [start,end) of transitions consumes
frames start..end inclusive. Clock period/tolerance must be supplied by the
frozen source mapping, not estimated from the window being checked.
"""
import math


def validate_window_context(context):
    def need(value, reason):
        if not value:
            raise ValueError(reason)

    need(isinstance(context, dict), 'REALIZED_WINDOW_CONTEXT_REQUIRED')
    need(context.get('origin') == 'ACTUAL_DATASET_WINDOWS', 'ACTUAL_WINDOW_INDEX_REQUIRED')
    frames = context.get('frames')
    windows = context.get('windows')
    need(isinstance(frames, list) and len(frames) >= 9, 'FRAME_CONTEXT_REQUIRED')
    need(isinstance(windows, list) and bool(windows), 'ACTUAL_WINDOWS_REQUIRED')
    period, tolerance = context.get('sample_period'), context.get('timestamp_tolerance')
    need(type(period) in (int, float) and math.isfinite(period) and period > 0,
         'FROZEN_SAMPLE_PERIOD_REQUIRED')
    need(type(tolerance) in (int, float) and math.isfinite(tolerance)
         and 0 <= tolerance < period / 2, 'INVALID_CLOCK_TOLERANCE')
    binding = context.get('source_mapping_sha256')
    need(isinstance(binding, str) and len(binding) == 64
         and all(c in '0123456789abcdef' for c in binding), 'SOURCE_MAPPING_BINDING_REQUIRED')
    allowed = context.get('allowed_stages')
    need(isinstance(allowed, list) and bool(allowed)
         and all(isinstance(s, str) and s and s == s.lower()
                 and s not in {'unknown', 'navigate', 'done', 'task complete'} for s in allowed),
         'APPROVED_STAGE_MAPPING_REQUIRED')
    seen = set()
    for window in windows:
        need(isinstance(window, dict), 'INVALID_WINDOW')
        a, b = window.get('start'), window.get('end')
        need(type(a) is int and type(b) is int and b - a == 8
             and 0 <= a < b < len(frames), 'EIGHT_TRANSITIONS_REQUIRE_NINE_FRAMES')
        need((a, b) not in seen, 'DUPLICATE_WINDOW')
        seen.add((a, b))
        selected = frames[a:b + 1]
        for field in ('episode', 'subtask', 'control_stage', 'camera'):
            values = [f.get(field) for f in selected]
            need(all(type(v) in (str, int) and str(v).strip()
                     and str(v).lower() not in {'unknown', 'none'} for v in values),
                 'MISSING_FRAME_' + field.upper())
            need(all(v == values[0] for v in values), 'WINDOW_CROSSES_' + field.upper())
        need(selected[0]['control_stage'] in allowed, 'EXCLUDED_OR_UNVERIFIED_STAGE')
        for left, right in zip(selected, selected[1:]):
            i, j = left.get('source_frame'), right.get('source_frame')
            need(type(i) is int and type(j) is int and i >= 0 and j == i + 1,
                 'NONCONTIGUOUS_SOURCE_FRAMES')
            t, u = left.get('timestamp'), right.get('timestamp')
            need(all(type(v) in (int, float) and math.isfinite(v) for v in (t, u)),
                 'INVALID_TIMESTAMP')
            need(u > t and abs((u - t) - period) <= tolerance,
                 'WINDOW_CROSSES_TIMESTAMP_GRID')
    return {'status': 'REALIZED_WINDOW_CONTEXT_PASS', 'windows': len(seen),
            'labels_created': False, 'release_granted': False}
