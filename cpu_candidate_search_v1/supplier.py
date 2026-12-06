"""Persistent CPU Supplier adapter (the Codex integration point).

Codex calls generate_all(parents_by_task, exhausted) once per tick with
previously verified native-state/role inputs; it owns enqueueing through
the existing Q9-guarded ResidentPort. This module never writes the
Ledger, never touches Supervisor/Broker/GPU, and is deterministic:
same inputs -> byte-identical candidate order and fingerprints.
"""
from __future__ import annotations
from . import d3_alcohol, d4_washing, d4_stackcans

GENERATORS = {"AlcoholServingPrep": d3_alcohol.generate,
              "ReturnWashingSupplies": d4_washing.generate,
              "StackCans": d4_stackcans.generate}


def generate_all(parents_by_task, exhausted_fingerprints=frozenset(),
                 stackcans_predicate=None, max_per_parent=None):
    candidates, rejections = [], {}
    for task in sorted(parents_by_task):
        gen = GENERATORS[task]
        for parent in sorted(parents_by_task[task], key=lambda p: p["episode"]):
            kw = {"exhausted_fingerprints": exhausted_fingerprints,
                  "max_per_parent": max_per_parent}
            if task == "StackCans":
                kw["predicate"] = stackcans_predicate
            found, rej = gen(parent, **kw)
            candidates.extend(found)
            st = rej.stats()
            st["rows"] = rej.rows
            rejections[f"{parent['family']}/{task}/ep{parent['episode']}"] = st
    totals = {}
    for st in rejections.values():
        for k, v in st["by_reason"].items():
            totals[k] = totals.get(k, 0) + v
    return {"candidates": candidates,
            "rejection_statistics": {"by_parent": rejections,
                                     "by_reason_total": dict(sorted(totals.items())),
                                     "candidates_prepared": len(candidates)}}
