"""Push Out maths (core/pushout.py), without Blender.

python tests/pushout_core_test.py

On small skins whose answers are known (a flat patch, a right-angle recess, facing walls, a thin slab, a skin
that moves between two frames): the iterated move, what a seed keeps when it can't reach the gap, inverse
skinning with its checks, the falloff along the edges, and the split of what stays under the skin. The nearest
points come from a brute-force search here, in place of Blender's BVH tree. Lengths are in metres, depths in mm.
"""
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _plainpath  # noqa: E402,F401  (mfb.dna / mfb.core without Blender)
from mfb.core import penetration as P  # noqa: E402
from mfb.core import pushout as U  # noqa: E402

fails = 0
MM = 1000.0                                             # mm per unit: the skins are in metres


def check(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"[{'PASS' if cond else 'FAIL'}] {label}{' - ' + detail if detail else ''}")


def closest_on_triangle(p, a, b, c):
    """Ericson's closest point on triangle abc to p."""
    ab, ac, ap = b - a, c - a, p - a
    d1, d2 = ab @ ap, ac @ ap
    if d1 <= 0 and d2 <= 0:
        return a
    bp = p - b
    d3, d4 = ab @ bp, ac @ bp
    if d3 >= 0 and d4 <= d3:
        return b
    vc = d1 * d4 - d3 * d2
    if vc <= 0 and d1 >= 0 and d3 <= 0:
        return a + d1 / (d1 - d3) * ab
    cp = p - c
    d5, d6 = ab @ cp, ac @ cp
    if d6 >= 0 and d5 <= d6:
        return c
    vb = d5 * d2 - d1 * d6
    if vb <= 0 and d2 >= 0 and d6 <= 0:
        return a + d2 / (d2 - d6) * ac
    va = d3 * d6 - d5 * d4
    if va <= 0 and (d4 - d3) >= 0 and (d5 - d6) >= 0:
        return b + (d4 - d3) / ((d4 - d3) + (d5 - d6)) * (c - b)
    den = 1.0 / (va + vb + vc)
    return a + ab * vb * den + ac * vc * den


def skin_of(quads, points):
    """A Skin of quads (each 4 vertex indices, wound outward), one mesh."""
    pts = np.asarray(points, float)
    tris = np.array([t for a, b, c, d in quads for t in ((a, b, c), (a, c, d))])
    return P.Skin(pts, tris, np.zeros(len(pts)), 1e-9)


def querier(skin, log=None):
    """A skin query as Push Out makes it: (signed mm, ambiguous, unit pseudo-normal) of world points."""
    def query(points):
        q, ti = [], []
        for p in np.asarray(points, float):
            best = (np.inf, None, -1)
            for i, (a, b, c) in enumerate(skin.points[skin.tris]):
                x = closest_on_triangle(p, a, b, c)
                d = np.linalg.norm(p - x)
                if d < best[0] - 1e-15:
                    best = (d, x, i)
            q.append(best[1])
            ti.append(best[2])
        out = skin.classify(points, np.array(q), np.array(ti), MM, normals=True)
        if log is not None:
            log.extend(out[0].tolist())
        return out
    return query


L = 0.01                                                # 10 mm: the skins' edges are far from the points


def wall(x, facing=1):
    """A wall at x, its outside towards +x (facing 1) or -x (facing -1)."""
    pts = [(x, -L, -L), (x, -L, L), (x, L, L), (x, L, -L)]
    return [(0, 3, 2, 1) if facing > 0 else (0, 1, 2, 3)], pts


def skin_walls(*walls):
    quads, pts = [], []
    for q, p in walls:
        quads += [tuple(i + len(pts) for i in quad) for quad in q]
        pts += p
    return skin_of(quads, pts)


# --- a flat patch: a seed 2 mm under it ends Gap above
flat = skin_of([(0, 1, 2, 3)], [(-L, -L, 0), (L, -L, 0), (L, L, 0), (-L, L, 0)])
check("the flat patch faces up", np.allclose(flat.face_normals[:, 2], 1.0))
best, c, status = U.push([(0.001, 0.002, -0.002)], querier(flat), 1.0, MM)
check("flat: a seed 2 mm under ends 1 mm above, within 0.05 mm", status[0] == U.CLEARED and abs(c[0] - 1.0) <= 0.05
      and abs(best[0, 2] * MM - 1.0) <= 0.05 and np.allclose(best[0, :2], (0.001, 0.002)), f"{c[0]:.4f} mm")

# --- a right-angle recess: a wall at x = 0 facing +x and a floor at y = 0 facing +y, sharing the edge x = y = 0
recess_pts = [(0, 0, -L), (0, 0, L), (0, L, L), (0, L, -L), (L, 0, L), (L, 0, -L)]
recess = skin_of([(0, 3, 2, 1), (0, 1, 4, 5)], recess_pts)
check("the recess: its wall faces +x, its floor +y", np.allclose(recess.face_normals[:2], (1, 0, 0))
      and np.allclose(recess.face_normals[2:], (0, 1, 0)), str(recess.face_normals.round(3)))
log = []
best, c, status = U.push([(-0.0008, -0.0006, 0.0)], querier(recess, log), 1.0, MM)
check("recess: the seed starts 1 mm under (at the corner)", abs(log[0] + 1.0) < 1e-9, f"{log[0]:.4f}")
check("recess: the clearances go 0.614, 0.814, 1 mm and it converges", np.allclose(log[1:], [
      math.sqrt(2) - 0.8, math.sqrt(2) - 0.6, 1.0], atol=1e-9) and status[0] == U.CLEARED
      and np.allclose(best[0] * MM, (1.0, 1.0, 0.0), atol=1e-9), str(np.round(log, 4)))

# --- facing walls: what a seed keeps when it can't reach the gap
for gap_between, label in ((0.25, "0.25"), (1.5, "1.5"), (1.0, "1")):
    walls = skin_walls(wall(0.0, 1), wall(gap_between / MM, -1))
    start = np.array([(-0.0001, 0.0, 0.0)])
    best, c, status = U.push(start, querier(walls), 1.0, MM)
    if label == "0.25":
        check("walls 0.25 mm apart, a seed 0.10 mm inside one: no step improves on the start, it is skipped",
              status[0] == U.SKIPPED and np.array_equal(best, start) and abs(c[0] + 0.1) < 1e-9, f"{c[0]:.4f}")
    elif label == "1.5":
        check("walls 1.5 mm apart: the seed ends between them, short of Gap", status[0] == U.SHORT
              and 0.0 < best[0, 0] * MM < 1.5 and 0.0 <= c[0] < 0.95, f"x {best[0, 0] * MM:.3f} mm, {c[0]:.3f}")
    else:
        check("walls 1 mm apart, candidates on the skin (clearance 0): short of Gap", status[0] == U.SHORT
              and abs(c[0]) < 1e-9, f"{c[0]:.2e}")


def ambiguous_after_one(points):
    """A flat skin whose second query on is ambiguous (a nearest point on an open edge)."""
    calls[0] += 1
    s, a, n = querier(flat)(points)
    if calls[0] > 1:
        a = np.ones_like(a)
    return s, a, n


calls = [0]
best, c, status = U.push([(0.0, 0.0, -0.002)], ambiguous_after_one, 1.0, MM)
check("an ambiguous candidate isn't kept: no better one, the seed is skipped", status[0] == U.SKIPPED
      and np.allclose(best[0], (0, 0, -0.002)) and calls[0] == 2, f"{status[0]} after {calls[0]} queries")

# --- seeds: under at some frame, not protected, not frozen; each at its deepest frame
signed = np.array([[-2.0, -1.0, -0.5, 3.0, -0.005, -1.0],
                   [-1.0, -3.0, -0.5, -2.0, 1.0, -4.0]])
amb = np.zeros_like(signed, bool)
amb[0, 5] = True
seed, frame, frozen, under_any = U.seeds(signed, amb, np.array([0, 0, 0, 1, 0, 0], bool))
check("seeds: under at a frame, neither protected nor frozen (ambiguous at any frame)", seed.tolist()
      == [True, True, True, False, False, False] and frozen.tolist() == [False] * 5 + [True]
      and under_any.tolist() == [True, True, True, True, False, True], f"{seed} {frozen}")
check("seeds: each at its deepest frame, the earliest on a tie", frame[:3].tolist() == [0, 1, 0], str(frame))
seed1, frame1, *_ = U.seeds(signed[0], amb[0], np.zeros(6, bool))
check("seeds at one frame (the displayed pose)", frame1[seed1].tolist() == [0, 0, 0] and seed1.sum() == 3)

# --- inverse skinning: a rig scaled 2x along X, the garment on other axes, a bone turned 90 degrees about Z


def rot(axis, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    m = np.eye(4)
    i, j = [(1, 2), (2, 0), (0, 1)][axis]
    m[i, i], m[i, j], m[j, i], m[j, j] = c, -s, s, c
    return m


def move(x, y, z):
    m = np.eye(4)
    m[:3, 3] = (x, y, z)
    return m


A = move(0.3, -0.1, 0.2) @ rot(2, 30) @ np.diag([2.0, 1.0, 1.0, 1.0])
O = move(0.1, 0.5, 1.0) @ rot(0, 90) @ rot(2, -45)
bones = np.stack([np.eye(4), move(0.0, 0.4, 1.2) @ rot(2, 90) @ move(0.0, -0.4, -1.2)])
groups, weights = np.array([[0, 1]]), np.array([[0.7, 0.3]])
co = np.array([(0.02, -0.03, 0.05)])
B = U.blend(groups, weights, bones)
arm_space = np.linalg.inv(A) @ O @ np.append(co[0], 1.0)            # the vertex in armature space, by hand
by_hand = A @ (0.7 * bones[0] @ arm_space + 0.3 * bones[1] @ arm_space)
check("posed: A B A^-1 O, as the Armature modifier deforms a vertex", np.allclose(U.posed(B, A, O, co)[0],
      by_hand[:3], atol=1e-12))
world = np.array([(0.0006, -0.0008, 0.0)])                          # 1 mm
J = U.jacobians(B, A, O)
d, ok = U.mesh_moves(world, J, O)
moved = U.posed(B, A, O, co + d)[0] - U.posed(B, A, O, co)[0]
fd = np.stack([U.posed(B, A, O, co + e)[0] - U.posed(B, A, O, co)[0] for e in np.eye(3)], axis=1)
check("inverse skinning: a 1 mm world move gives the expected mesh move", ok[0]
      and np.allclose(d[0], np.linalg.solve(fd, world[0]), atol=1e-12), str(d[0]))
check("... and the posed result is 1 mm away, where asked", np.allclose(moved, world[0], atol=1e-12)
      and abs(np.linalg.norm(moved) * MM - 1.0) < 1e-9, str(moved * MM))

# --- skips: a singular blend, a near-singular one, and a well-conditioned one that amplifies 1000 times
Rz180, Rx180, Ry180 = rot(2, 180), rot(0, 180), rot(1, 180)
I4 = np.eye(4)
cases = {"singular (identity and a 180 degree turn, equal weights)": ([I4, Rz180], [0.5, 0.5]),
         "near-singular (condition number 125)": ([I4, Rz180], [0.504, 0.496]),
         "identity and 180 degree turns about X, Y, Z (well conditioned, 1000x)": (
             [I4, Rx180, Ry180, Rz180], [0.25075, 0.24975, 0.24975, 0.24975])}
for label, (mats, w) in cases.items():
    B = U.blend(np.array([range(len(mats))]), np.array([w]), np.stack(mats))
    J = U.jacobians(B, np.eye(4), np.eye(4))
    d, ok = U.mesh_moves(np.array([(0.001, 0.0, 0.0)]), J, np.eye(4))
    check(f"skipped, no move: {label}", not ok[0] and not d.any(), str(np.linalg.svd(J[0], compute_uv=False)))
B = U.blend(np.array([[0, 1, 2, 3]]), np.array([[0.25075, 0.24975, 0.24975, 0.24975]]),
            np.stack([I4, Rx180, Ry180, Rz180]))
check("... that blend is 0.001 times identity", np.allclose(B[0][:3, :3], 0.001 * np.eye(3)))
B = U.blend(np.array([[0, 1]]), np.array([[0.6, 0.4]]), np.stack([I4, Rz180]))
d, ok = U.mesh_moves(np.array([(0.0, 0.0, 0.001)]), U.jacobians(B, I4, I4), I4)
check("a blend that keeps Z: a move along Z goes through", ok[0] and np.allclose(d[0], (0, 0, 0.001)))
check("blend: weights 0 or below the modifier's 1e-4 total deform nothing; no group is identity",
      np.allclose(U.blend(np.array([[1, -1]]), np.array([[0.00005, 0.9]]), np.stack([I4, Rz180]))[0], I4)
      and np.allclose(U.blend(np.array([[0, 1]]), np.array([[0.0, 0.2]]), np.stack([I4, Rz180]))[0], Rz180))

# --- falloff along an edge chain 0-1-...-8
chain = U.adjacency([(i, i + 1) for i in range(8)], 9)
none = np.zeros(9, bool)
m, src = U.falloff(chain, [0], np.array([(1.0, 0, 0)]), 3, none)
check("falloff 3: the moves are (3/4)^2, (2/4)^2, (1/4)^2 of the seed's", np.allclose(m[:, 0],
      [0, 0.5625, 0.25, 0.0625, 0, 0, 0, 0, 0]) and src.tolist() == [-1, 0, 0, 0] + [-1] * 5, str(m[:, 0]))
m, _ = U.falloff(chain, [0], np.array([(1.0, 0, 0)]), 0, none)
check("falloff 0: no neighbour moves", not m.any())
fixed = none.copy()
fixed[2] = True
m, _ = U.falloff(chain, [0], np.array([(1.0, 0, 0)]), 3, fixed)
check("a protected neighbour stays put (the rings go on past it)", m[2, 0] == 0 and np.isclose(m[3, 0], 0.0625)
      and np.isclose(m[1, 0], 0.5625))
m, src = U.falloff(chain, [0, 4], np.array([(1.0, 0, 0), (2.0, 0, 0)]), 3, none)
check("two seeds reaching one vertex: the longer move", np.isclose(m[2, 0], 0.5) and src[2] == 1, str(m[:, 0]))
m, src = U.falloff(chain, [0, 4], np.array([(1.0, 0, 0), (-1.0, 0, 0)]), 3, none)
check("equal and opposite moves: the lower seed index", np.isclose(m[2, 0], 0.25) and src[2] == 0, str(m[:, 0]))
m, _ = U.falloff(chain, [0, 2], np.array([(0.0, 0, 0), (1.0, 0, 0)]), 3, none)
check("seeds take no falloff move; a skipped seed (no move) moves no neighbour", m[0, 0] == 0 and m[2, 0] == 0
      and np.isclose(m[1, 0], 0.5625) and np.isclose(m[4, 0], 0.25), str(m[:, 0]))

# --- a thin slab (1 mm): a seed 0.1 mm inside its upper face, its neighbour 0.05 mm below the lower face
T = 0.001
slab_pts = [(x, y, z) for x in (-L, L) for y in (-L, L) for z in (0.0, T)]
slab = skin_of([(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)], slab_pts)
check("the slab is closed and wound outward", not slab.edges.any()
      and querier(slab)(np.array([(0, 0, T / 2)]))[0][0] < 0)
q = querier(slab)
pts = np.array([(0.0, 0.0, T - 0.0001), (0.0001, 0.0, -0.00005)])
s, a, _ = q(pts)
seed, *_ = U.seeds(s, a, np.zeros(2, bool))
check("the slab: the seed is under, its neighbour is not", seed.tolist() == [True, False], str(s))
best, c, status = U.push(pts[:1], q, 1.0, MM)
d, ok = U.mesh_moves(best - pts[:1], np.eye(3)[None], np.eye(4))
m, _ = U.falloff(U.adjacency([(0, 1)], 2), [0], d, 3, np.zeros(2, bool))
moved_to = q(pts[1:] + m[1:])[0]
back = U.put_back(np.array([1, 1], bool), np.array([1, 0], bool), np.zeros(2, bool), np.r_[False, moved_to[0] < 0])
check("... the seed goes 1 mm above; its neighbour's falloff move puts it under: it is put back",
      status[0] == U.CLEARED and m[1].any() and back.tolist() == [False, True], f"{c[0]:.3f} mm, {m[1] * MM}")
check("put_back: only moved neighbours newly under", U.put_back(
      np.array([1, 1, 1, 0], bool), np.array([1, 0, 0, 0], bool), np.array([0, 1, 0, 0], bool),
      np.ones(4, bool)).tolist() == [False, False, True, False])

# --- choose: candidates compared where the float32 mesh can put them (4096 m out, a float32 step is 0.488 mm)
X0 = 4096.0
STEP = float(np.spacing(np.float32(X0)))
check("a float32 step at 4096 m is 0.488 mm", abs(STEP * MM - 0.48828125) < 1e-9)


def ramp(points):
    """Clearance by the offset along x from X0, in mm: candidates asked at 0.4 and 0.8 mm (equal, 0.19 mm) land at
    one and two float32 steps, -0.08 and 0.43 mm."""
    off = (np.asarray(points)[:, 0] - X0) * MM
    c = np.interp(off, [0.0, 0.4, 0.48828125, 0.8, 0.9765625], [-0.06, 0.19, -0.08, 0.19, 0.43])
    return c, np.zeros(len(c), bool), np.tile((1.0, 0.0, 0.0), (len(c), 1))


def chosen(start, cand, J, query):
    """carry, then pick by the clearance query gives where each candidate lands (start + J d)."""
    D, ok = U.carry(start, cand, np.ones(cand.shape[:2], bool), J, np.eye(4), start)
    clear = np.array([query(start + np.einsum("nij,nj->ni", J, D[:, k]))[0] for k in range(D.shape[1])]).T
    return U.pick(D, ok, clear, query(start)[0])


start = np.array([(X0, 0.0, 0.0)])
cand = np.array([[(X0, 0, 0), (X0 + 0.0004, 0, 0), (X0 + 0.0008, 0, 0)]])
d, c = chosen(start, cand, np.eye(3)[None], ramp)
check("carry and pick: the candidate that lands clearest wherever it can be stored (two steps, 0.43 mm)",
      np.isclose(d[0, 0], 2 * STEP) and np.isclose(c[0], 0.43), f"{d[0] * MM} mm, {c[0]:.3f}")
d, c = chosen(start, cand[:, :2], np.eye(3)[None], ramp)
check("... and none at all when the only one lands deeper than the start", not d.any() and np.isclose(c[0], -0.06),
      f"{d[0] * MM} mm, {c[0]:.3f}")
D, ok = U.carry(start, np.array([[(X0, 0, 0), (X0 + 0.00012, 0, 0)]]), np.ones((1, 2), bool), 0.4 * np.eye(3)[None],
                np.eye(4), start)
check("... and none when the stored move is over 3 times the move asked for (0.488 mm for 0.12 mm)", not ok.any(),
      f"{D[0, 1] * MM} mm")
d, c = U.pick(np.ones((2, 3, 3)), np.array([[0, 1, 1], [0, 1, 0]], bool), np.array([[9, -0.5, 0.2], [9, -2, 5]]),
              np.array([-1.0, -1.0]))
check("pick: the clearest usable candidate; none when it isn't clearer than the start (the start's 9 mm and an "
      "unusable 5 mm don't count)", d[0].any() and np.isclose(c[0], 0.2) and not d[1].any() and c[1] == -1.0, str(c))

# --- the deepest frame: the skin moves between two frames (frame 0 a wall facing +x, frame 1 a floor facing +y)
frame_skins = [querier(skin_walls(wall(0.0, 1))),
               querier(skin_of([(0, 1, 2, 3)], [(-L, 0, -L), (-L, 0, L), (L, 0, L), (L, 0, -L)]))]
check("frame 1's skin is a floor facing +y", frame_skins[1](np.array([(0, 0.001, 0)]))[0][0] > 0)
pts = np.array([(-0.002, -0.001, 0.0), (-0.001, -0.003, 0.0)])   # a: deepest at frame 0, b at frame 1
signed = np.stack([frame_skins[f](pts)[0] for f in range(2)])
amb = np.zeros_like(signed, bool)
seed, frame, *_ = U.seeds(signed, amb, np.zeros(2, bool))
check("two seeds whose deepest frames differ", seed.all() and frame.tolist() == [0, 1], str(signed))
new = pts.copy()
for f in range(2):
    at = np.flatnonzero(seed & (frame == f))
    new[at], _, _ = U.push(pts[at], frame_skins[f], 1.0, MM)
check("each takes its own frame's move (a along +X, b along +Y)", np.allclose(new[0], (0.001, -0.001, 0))
      and np.allclose(new[1], (-0.001, 0.001, 0)), str(new * MM))
tally = P.Tally()
for f in range(2):
    s, a, _ = frame_skins[f](new)
    tally.add("G", f, s, a, new)
split = U.after(signed.min(0) < -P.UNDER_MM, tally.meshes["G"]["under"], seed, np.zeros(2, bool))
check("each is reported still under at the other frame, with its depth and frame", split["seeds"].all()
      and tally.worst["depth"] == 1.0 and tally.worst["frame"] == 0 and tally.worst["vertex"] == 1,
      str(tally.worst))

# --- what stays under after the push
split = U.after(np.array([1, 1, 0, 1, 0], bool), np.array([1, 0, 1, 1, 0], bool), np.array([1, 1, 0, 0, 0], bool),
                np.array([0, 0, 0, 1, 1], bool))
check("after: seeds still under, newly under, protected or frozen", split["seeds"].tolist() == [1, 0, 0, 0, 0]
      and split["new"].tolist() == [0, 0, 1, 0, 0] and split["fixed"].tolist() == [0, 0, 0, 1, 0])

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
