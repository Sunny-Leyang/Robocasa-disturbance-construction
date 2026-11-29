"""Deterministic CPU candidate-search core for RPCL D3/D4 (v1).

Pure CPU: stdlib + numpy only. No mujoco/robosuite/torch/GPU imports.
Semantics are copied from the frozen contracts, never relaxed:
  runtime/rpcl_v2_policy.json  D3 place-only, D4 pick/place, window 8/8
  runtime/rpcl_generation_v2.py plan_candidate / subtask_span (half-open)
A candidate produced here is NEEDS_STATIC_MESH_VALIDATION, never a
Static/Prefix/Full PASS. Intervention semantics are task-module inputs,
not invented here.
"""
from __future__ import annotations
import hashlib, json

VERSION = "rpcl-cpu-candidate-search/1"
PRE, POST, K = 8, 8, 8
ALLOWED = {"D3": {"place"}, "D4": {"pick", "place"}}


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode()


def fingerprint(family, task, parent_source_id, event, body, intervention, source_files):
    """Same field set as admission_discovery.candidate_fingerprint."""
    return hashlib.sha256(canonical({
        "family": family, "task": task, "parent_source_id": parent_source_id,
        "event": int(event), "body": body, "intervention": intervention,
        "source_files": source_files})).hexdigest()


def subtask_span(stages, names, subtasks, event):
    n = len(stages)
    if len(names) != n or len(subtasks) != n or not 0 <= event < n - 1:
        raise ValueError("INVALID_OFFICIAL_ANNOTATIONS_OR_EVENT")
    if int(subtasks[event]) < 0 or not str(names[event]).strip():
        raise ValueError("UNRESOLVED_OFFICIAL_SUBTASK")
    keys = list(zip(subtasks, names, stages))
    a, b = event, event + 1
    while a > 0 and keys[a - 1] == keys[event]:
        a -= 1
    while b < n and keys[b] == keys[event]:
        b += 1
    return a, b


def legal_events(stages, names, subtasks, family):
    """Exhaustive legal events: whole 17-frame window inside one subtask.

    Replaces sampled search (sample_events(near, 12)): every event with
    span_start <= event-8 and event+9 <= span_end is returned, sorted.
    """
    if family not in ALLOWED:
        raise ValueError("UNKNOWN_FAMILY")
    out, seen_spans = [], set()
    n = len(stages)
    for e in range(n - 1):
        if stages[e] not in ALLOWED[family]:
            continue
        a, b = subtask_span(stages, names, subtasks, e)
        seen_spans.add((a, b))
        if e - PRE >= a and e + POST + 1 <= b:
            out.append(e)
    return out, sorted(seen_spans)


def plan(family, stages, names, subtasks, event):
    a, b = subtask_span(stages, names, subtasks, event)
    if stages[event] not in ALLOWED[family]:
        raise ValueError("FAMILY_STAGE_NOT_ALLOWED")
    start, end = event - PRE, event + POST + 1
    if start < a or end > b:
        raise ValueError("INSUFFICIENT_CONTEXT_WITHIN_OFFICIAL_SUBTASK")
    return {"version": VERSION, "family": family, "event_transition": event,
            "subtask_start": a, "subtask_end_exclusive": b,
            "official_stage": stages[event], "official_subtask_name": names[event],
            "frame_start": start, "frame_end_exclusive": end,
            "pre_transitions": PRE, "post_transitions": POST, "k": K}


class Reject:
    """Collect rejection statistics without discarding any candidate."""
    def __init__(self):
        self.rows = []

    def add(self, episode, event, reason, detail=None):
        self.rows.append({"episode": episode, "event": event,
                          "reason": reason, "detail": detail})

    def stats(self):
        by = {}
        for r in self.rows:
            by[r["reason"]] = by.get(r["reason"], 0) + 1
        return {"total_rejected": len(self.rows),
                "by_reason": dict(sorted(by.items()))}
