"""AABB geometry screens. Thresholds are the frozen ones (>=0.025 m gaps,
25 mm support margin); EPS is numerical only, never a physical margin."""
from __future__ import annotations
import numpy as np

MIN_GAP_M = 0.025
SUPPORT_MARGIN_M = 0.025


def aabb_gap(a_min, a_max, b_min, b_max) -> float:
    a_min, a_max, b_min, b_max = (np.asarray(x, float) for x in (a_min, a_max, b_min, b_max))
    d = np.maximum(np.maximum(b_min - a_max, a_min - b_max), 0.0)
    if np.all(np.minimum(a_max, b_max) - np.maximum(a_min, b_min) > 0):
        return 0.0  # overlap in every axis -> penetrating/contacting AABBs
    return float(np.linalg.norm(d))


def point_aabb_distance(p, b_min, b_max) -> float:
    p, b_min, b_max = np.asarray(p, float), np.asarray(b_min, float), np.asarray(b_max, float)
    return float(np.linalg.norm(np.maximum(np.maximum(b_min - p, p - b_max), 0.0)))


def support_margin(obstacle_min_xy, obstacle_max_xy, support_min_xy, support_max_xy) -> float:
    """Signed inset of obstacle footprint inside support footprint (m)."""
    o0, o1, s0, s1 = (np.asarray(x, float) for x in
                      (obstacle_min_xy, obstacle_max_xy, support_min_xy, support_max_xy))
    return float(min(np.min(o0 - s0), np.min(s1 - o1)))


def sweep_clearance(door_positions, obstacle_min, obstacle_max) -> float:
    """Min AABB gap over sampled door poses; <MIN_GAP means penetration risk."""
    return min(aabb_gap(p[0], p[1], obstacle_min, obstacle_max) for p in door_positions)
