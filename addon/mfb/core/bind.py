"""Bind to Body maths: skin weights read off a source surface, handed over to one joint along an axis,
then cut to a number of influences per vertex and normalized.

Weights are kept sparse, as three flat arrays of the same length: `rows` (target vertex), `joints`
(joint index) and `weights`. No bpy here, so it runs in plain Python for tests.
"""
from __future__ import annotations

import numpy as np


def barycentric(p: np.ndarray, a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
    """(T, 3) barycentric weights of points `p` in triangles (a, b, c), all (T, 3). The points lie on their
    triangle (nearest points on a surface); weights are clipped to [0, 1] and sum to 1. A degenerate
    triangle gives its points equal weights."""
    v0, v1, v2 = b - a, c - a, p - a
    d00 = np.einsum("ij,ij->i", v0, v0)
    d01 = np.einsum("ij,ij->i", v0, v1)
    d11 = np.einsum("ij,ij->i", v1, v1)
    d20 = np.einsum("ij,ij->i", v2, v0)
    d21 = np.einsum("ij,ij->i", v2, v1)
    den = d00 * d11 - d01 * d01
    ok = np.abs(den) > 1e-20 * np.maximum(d00 * d11, 1e-30)
    safe = np.where(ok, den, 1.0)
    v = np.where(ok, (d11 * d20 - d01 * d21) / safe, 1.0 / 3.0)
    w = np.where(ok, (d00 * d21 - d01 * d20) / safe, 1.0 / 3.0)
    bary = np.clip(np.stack([1.0 - v - w, v, w], axis=1), 0.0, 1.0)
    total = bary.sum(axis=1, keepdims=True)
    return bary / np.where(total > 0.0, total, 1.0)


def merge(rows: np.ndarray, joints: np.ndarray, weights: np.ndarray,
          joint_count: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Sum the weights of entries with the same row and joint, and drop the zero ones. Sorted by row, then
    joint."""
    rows = np.asarray(rows, np.int64)
    joints = np.asarray(joints, np.int64)
    weights = np.asarray(weights, np.float64)
    keys = rows * joint_count + joints
    uniq, inverse = np.unique(keys, return_inverse=True)
    summed = np.bincount(inverse.ravel(), weights=weights, minlength=len(uniq))
    keep = summed > 0.0
    uniq, summed = uniq[keep], summed[keep]
    return uniq // joint_count, uniq % joint_count, summed


def interpolate(corners: np.ndarray, bary: np.ndarray, src_joints: np.ndarray, src_weights: np.ndarray,
                joint_count: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Weights of T target points, each lying in a source triangle: the triangle's corner weights blended by
    the point's barycentric weights.

    corners: (T, 3) source vertex of each corner; bary: (T, 3); src_joints / src_weights: (V, K) the joints
    and weights of each source vertex (weight 0 for unused slots).
    """
    t, k = len(corners), src_joints.shape[1]
    j = src_joints[corners].reshape(t, 3 * k)
    w = (src_weights[corners] * bary[:, :, None]).reshape(t, 3 * k)
    rows = np.repeat(np.arange(t), 3 * k)
    return merge(rows, j.ravel(), w.ravel(), joint_count)


def band(points: np.ndarray, start: np.ndarray, end: np.ndarray, lo: float, hi: float) -> np.ndarray:
    """(P,) how far each point is into a band along the axis from `start` to `end`: 0 below `lo`, 1 above
    `hi`, smooth in between. `lo` and `hi` are fractions of the axis (0 at `start`, 1 at `end`), so the band
    scales with the character."""
    axis = np.asarray(end, np.float64) - np.asarray(start, np.float64)
    length2 = float(axis @ axis)
    if length2 <= 0.0:
        raise ValueError("the band's two ends are at the same place")
    t = (np.asarray(points, np.float64) - start) @ axis / length2
    if hi <= lo:
        return (t >= hi).astype(np.float64)
    x = np.clip((t - lo) / (hi - lo), 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def hand_over(rows: np.ndarray, joints: np.ndarray, weights: np.ndarray, amount: np.ndarray, joint: int,
              joint_count: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Give `amount[row]` (0..1) of each row's weight to `joint`, scaling its other weights down by the rest."""
    amount = np.clip(np.asarray(amount, np.float64), 0.0, 1.0)
    w = weights * (1.0 - amount[rows])
    moved = np.nonzero(amount > 0.0)[0]
    totals = np.bincount(rows, weights=weights, minlength=len(amount))
    give = amount[moved] * np.where(totals[moved] > 0.0, totals[moved], 1.0)
    return merge(np.concatenate([rows, moved]), np.concatenate([joints, np.full(len(moved), joint)]),
                 np.concatenate([w, give]), joint_count)


def limit(rows: np.ndarray, joints: np.ndarray, weights: np.ndarray,
          cap: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Keep the `cap` largest weights of each row (ties: lower joint index first) and scale them to sum to 1."""
    if cap < 1:
        raise ValueError("keep at least one influence per vertex")
    order = np.lexsort((joints, -weights, rows))
    rows, joints, weights = rows[order], joints[order], weights[order]
    first = np.ones(len(rows), bool)
    first[1:] = rows[1:] != rows[:-1]
    starts = np.maximum.accumulate(np.where(first, np.arange(len(rows)), 0))
    keep = (np.arange(len(rows)) - starts) < cap
    rows, joints, weights = rows[keep], joints[keep], weights[keep]
    totals = np.bincount(rows, weights=weights)
    weights = weights / totals[rows]
    order = np.lexsort((joints, rows))
    return rows[order], joints[order], weights[order]
