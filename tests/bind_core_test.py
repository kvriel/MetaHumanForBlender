"""Bind to Body maths (core/bind.py), in plain Python: no Blender, no Epic data.

python tests/bind_core_test.py
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _plainpath  # noqa: E402,F401  (mfb.core without Blender)
from mfb.core import bind as B  # noqa: E402


def check(label, cond, detail=""):
    print(f"[{'PASS' if cond else 'FAIL'}] {label}{' - ' + detail if detail else ''}")


# barycentric: corners, centre, a degenerate triangle
a, b, c = np.array([[0.0, 0, 0]]), np.array([[1.0, 0, 0]]), np.array([[0.0, 1, 0]])
for p, want in (((0, 0, 0), (1, 0, 0)), ((1, 0, 0), (0, 1, 0)), ((0, 1, 0), (0, 0, 1)),
                ((1 / 3, 1 / 3, 0), (1 / 3, 1 / 3, 1 / 3)), ((0.5, 0.5, 0), (0, 0.5, 0.5))):
    got = B.barycentric(np.array([p], float), a, b, c)[0]
    check(f"barycentric of {p}", np.allclose(got, want), str(got))
got = B.barycentric(np.array([[0.0, 0, 0]]), a, a, a)[0]
check("degenerate triangle: equal weights", np.allclose(got, 1 / 3), str(got))

# merge: duplicates summed, zeros dropped, sorted
r, j, w = B.merge(np.array([1, 0, 1, 0]), np.array([2, 3, 2, 1]), np.array([0.25, 0.5, 0.25, 0.0]), 4)
check("merge sums duplicates and drops zeros", r.tolist() == [0, 1] and j.tolist() == [3, 2]
      and np.allclose(w, [0.5, 0.5]), f"{r} {j} {w}")

# interpolate: a point at a corner takes that corner's weights; the centre blends all three
src_j = np.array([[0, 1], [1, 2], [3, 0]])
src_w = np.array([[0.75, 0.25], [1.0, 0.0], [0.5, 0.5]])
corners = np.array([[0, 1, 2], [0, 1, 2]])
bary = np.array([[1.0, 0, 0], [1 / 3, 1 / 3, 1 / 3]])
r, j, w = B.interpolate(corners, bary, src_j, src_w, 4)
row0 = dict(zip(j[r == 0].tolist(), w[r == 0].tolist()))
row1 = dict(zip(j[r == 1].tolist(), w[r == 1].tolist()))
check("interpolate: a corner copies its weights", row0 == {0: 0.75, 1: 0.25}, str(row0))
want = {0: (0.75 + 0.5) / 3, 1: (0.25 + 1.0) / 3, 3: 0.5 / 3}
check("interpolate: the centre blends the corners", row1.keys() == want.keys()
      and all(np.isclose(row1[k], v) for k, v in want.items()), str(row1))

# band: fractions of the axis, smooth, any orientation and size
start, end = np.array([0.0, 0, 1.0]), np.array([0.0, 0, 1.2])
pts = np.array([[0, 0, 0.8], [0, 0, 0.9], [0.3, 0, 0.95], [0, 0, 1.0], [0, 0, 1.5]])
f = B.band(pts, start, end, -0.5, 0.0)
check("band: 0 below, 1 above, half way in the middle", np.allclose(f, [0, 0, 0.5, 1, 1]), str(f))
s = 1.1
f2 = B.band(pts * s, start * s, end * s, -0.5, 0.0)
check("band: scales with the character", np.allclose(f, f2))
rot = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float)      # Y up instead of Z up
f3 = B.band(pts @ rot.T, start @ rot.T, end @ rot.T, -0.5, 0.0)
check("band: follows the axis, not the world's up", np.allclose(f, f3))
f4 = B.band(pts, start, end, 0.0, 0.0)
check("band: equal ends give a step", np.allclose(f4, [0, 0, 0, 1, 1]), str(f4))
try:
    B.band(pts, start, start, 0.0, 1.0)
    check("band: two ends at the same place refused", False)
except ValueError:
    check("band: two ends at the same place refused", True)

# hand_over: part of each row moves to one joint, sums kept
rows, joints, weights = np.array([0, 0, 1, 2]), np.array([1, 2, 1, 4]), np.array([0.5, 0.5, 1.0, 1.0])
r, j, w = B.hand_over(rows, joints, weights, np.array([0.0, 0.25, 1.0, 0.5]), 4, 5)
rows_ = {i: dict(zip(j[r == i].tolist(), np.round(w[r == i], 6).tolist())) for i in range(4)}
check("hand_over: amount 0 leaves a row alone", rows_[0] == {1: 0.5, 2: 0.5}, str(rows_[0]))
check("hand_over: part of a row moves", rows_[1] == {1: 0.75, 4: 0.25}, str(rows_[1]))
check("hand_over: the joint already there adds up", rows_[2] == {4: 1.0}, str(rows_[2]))
check("hand_over: a row without weights gets the joint", rows_[3] == {4: 0.5}, str(rows_[3]))

# limit: the largest weights kept, normalized, ties by joint
rows = np.array([0] * 5 + [1, 1])
joints = np.array([0, 1, 2, 3, 4, 7, 5])
weights = np.array([0.1, 0.4, 0.2, 0.2, 0.1, 0.3, 0.3])
r, j, w = B.limit(rows, joints, weights, 2)
row0 = dict(zip(j[r == 0].tolist(), np.round(w[r == 0], 6).tolist()))
row1 = dict(zip(j[r == 1].tolist(), np.round(w[r == 1], 6).tolist()))
check("limit keeps the largest, sums to 1", row0 == {1: round(0.4 / 0.6, 6), 2: round(0.2 / 0.6, 6)}, str(row0))
check("limit keeps a row under the cap whole", row1 == {5: 0.5, 7: 0.5}, str(row1))
r, j, w = B.limit(rows, joints, weights, 8)
check("limit never exceeds the cap and every row sums to 1",
      np.allclose(np.bincount(r, weights=w), 1.0) and np.bincount(r).max() <= 8)
try:
    B.limit(rows, joints, weights, 0)
    check("limit refuses a cap of 0", False)
except ValueError:
    check("limit refuses a cap of 0", True)
