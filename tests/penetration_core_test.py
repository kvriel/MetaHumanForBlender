"""Penetration Report maths (core/penetration.py), without Blender.

python tests/penetration_core_test.py

On small meshes whose answers are known: a closed cube (inside is negative, outside positive, at a corner too), a
box without its lid (the rim is an open edge: points nearest it are ambiguous, points nearest a wall are not), the
lid as a second mesh (welded to the box it closes it; moved off, the rim opens again), and the counts and colours.
The nearest points come from a brute-force search here, in place of Blender's BVH tree.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _plainpath  # noqa: E402,F401  (mfb.dna / mfb.core without Blender)
from mfb.core import penetration as P  # noqa: E402

fails = 0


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


def nearest(skin, points):
    q, ti = [], []
    for p in np.asarray(points, float):
        best = (np.inf, None, -1)
        for i, (a, b, c) in enumerate(skin.points[skin.tris]):
            x = closest_on_triangle(p, a, b, c)
            d = np.linalg.norm(p - x)
            if d < best[0] - 1e-12:
                best = (d, x, i)
        q.append(best[1])
        ti.append(best[2])
    return np.array(q), np.array(ti)


def measure(skin, points, mm=1000.0):
    q, ti = nearest(skin, points)
    return skin.classify(points, q, ti, mm)


def vertex_normals(points, tris):
    n = np.zeros_like(points)
    for t in tris:
        a, b, c = points[t]
        fn = np.cross(b - a, c - a)
        n[t] += fn / np.linalg.norm(fn)
    return n / np.linalg.norm(n, axis=1, keepdims=True)


# A cube of side 2 around the origin, its faces wound outward.
CUBE = np.array([(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float)
QUADS = {"-x": (0, 1, 3, 2), "+x": (4, 6, 7, 5), "-y": (0, 4, 5, 1), "+y": (2, 3, 7, 6), "-z": (0, 2, 6, 4),
         "+z": (1, 5, 7, 3)}


def tris_of(quads):
    return np.array([t for a, b, c, d in quads for t in ((a, b, c), (a, c, d))])


# --- open edges
quad = tris_of([QUADS["+z"]])
check("a quad cut in two triangles has 4 open edges, not its diagonal", P.open_edges(quad).sum() == 4)
cube_tris = tris_of(QUADS.values())
check("a closed cube has no open edge", not P.open_edges(cube_tris).any() and not P.open_vertices(cube_tris, 8).any())
normals = vertex_normals(CUBE, cube_tris)
check("the cube's faces are wound outward",
      all(np.cross(*(CUBE[t[1:]] - CUBE[t[0]])) @ CUBE[t].mean(0) > 0 for t in cube_tris))

# --- the sign on a closed cube
cube = P.Skin(CUBE, cube_tris, np.zeros(8), 1e-6)
pts = np.array([(0, 0, 0.5), (0, 0, 1.5), (0.3, -0.2, -0.9), (2, 2, 2), (1.5, 1.5, 0), (0.95, 0.95, 0.95)])
s, amb = measure(cube, pts, mm=1000.0)
want = np.array([-500, 500, -100, 1000 * np.sqrt(3), 500 * np.sqrt(2), -50])
check("inside a face is negative, outside positive, in mm", np.allclose(s, want, atol=1e-6), str(s.round(3)))
check("nothing is ambiguous on a closed cube", not amb.any())
check("under the skin: the points inside", list(P.under(s, amb)) == [True, False, True, False, False, True])
check("a point outside at a corner (nearest point a vertex) is outside", s[3] > 0)
check("deepest: the point 0.5 inside, 500 mm", P.deepest(s, amb) == (0, 500.0))
check("the unit scale follows mm_per_unit", np.allclose(measure(cube, pts[:1], mm=10.0)[0], [-5.0]))

# --- an open box: the rim is open
box_tris = tris_of([q for k, q in QUADS.items() if k != "+z"])
box = P.Skin(CUBE, box_tris, np.zeros(8), 1e-6)
check("a box without its lid has 4 open edges around the rim", P.open_edges(box_tris).sum() == 4
      and box.open.sum() == 4 and box.open[[1, 3, 5, 7]].all())
pts = np.array([(0, 0.95, 1.1), (1.1, 1.1, 1.1), (0, 0, 0.9), (0, 0.9, 0.5)])
s, amb = measure(box, pts)
check("nearest the rim edge or a rim corner: ambiguous", list(amb[:2]) == [True, True], str(amb))
check("nearest a wall: not ambiguous, under", list(amb[2:]) == [False, False] and (s[2:] < 0).all(), str(s))
check("an ambiguous point is never counted under the skin", not P.under(s, amb)[:2].any())
check("deepest skips the ambiguous ones", P.deepest(s, amb)[0] == 2)

# --- the lid as a second mesh, welded to the box
LID = CUBE[[1, 5, 7, 3]]
lid_tris = np.array([(8, 9, 10), (8, 10, 11)])
both = np.concatenate([CUBE, LID])
tris = np.concatenate([box_tris, lid_tris])
groups = np.array([0] * 8 + [1] * 4)
ids = P.weld(both, np.flatnonzero(P.open_vertices(tris, len(both))), 1e-6, groups)
check("weld: the lid's corners take the box's rim vertices", list(ids[8:]) == [1, 5, 7, 3], str(ids[8:]))
check("weld: other vertices keep their own", list(ids[:8]) == list(range(8)))
closed = P.Skin(both, tris, groups, 1e-6)
check("box and lid welded: no open edge", not closed.edges.any() and not closed.open.any())
s, amb = measure(closed, np.array([(0, 0.95, 0.95), (0, 0.95, 1.1)]))
check("welded: at the seam, inside is under and outside is not, none ambiguous",
      not amb.any() and s[0] < 0 < s[1], f"{s.round(3)} {amb}")
moved = both.copy()
moved[8:, 2] += 0.01
apart = P.Skin(moved, tris, groups, 1e-3)
check("the lid 10 mm off with a 1 mm weld: both rims open", apart.edges.sum() == 8 and apart.open.sum() == 8)
near = P.Skin(moved, tris, groups, 0.011)
check("within the weld distance: closed", not near.edges.any())

same = P.Skin(both, tris, np.zeros(12), 1e-6)
check("open edges of one mesh never weld to each other (a hole stays open)", same.edges.sum() == 8)
# a hole 0.3 mm wide in one mesh, with the 0.5 mm weld distance: still open
hole = np.array([(0, 0, 0), (1, 0, 0), (0, 1, 0), (0.0003, 0.0001, 0), (0.0001, 0.0003, 0)], float)
hole_tris = np.array([(0, 1, 3), (1, 2, 4), (1, 4, 3), (0, 3, 4), (0, 4, 2)])
hole_tris = hole_tris[[0, 1, 2, 4]]                       # leave out the small triangle (0, 3, 4): the hole
h = P.Skin(hole, hole_tris, np.zeros(5), 0.0005)
check("a 0.3 mm hole in one mesh stays open with the 0.5 mm weld", h.open[[0, 3, 4]].all(), str(h.open))
# the same hole next to one open vertex of another mesh: one to one, it can close one rim vertex at most
# (the other mesh first, so its vertex has the lowest index and every rim vertex could take it)
other = np.array([(0.0001, 0.0001, 0.0), (5, 5, 1), (6, 5, 1)])
both2 = np.concatenate([other, hole])
tris2 = np.concatenate([np.array([(0, 1, 2)]), hole_tris + 3])
groups2 = np.array([1] * 3 + [0] * 5)
check("weld without groups: every vertex keeps its own id, even 0.1 mm apart", P.weld(
      np.array([[0.0, 0.0, 0.0], [0.0001, 0.0, 0.0]]), [0, 1], 0.0005).tolist() == [0, 1])
ids2 = P.weld(both2, np.flatnonzero(P.open_vertices(tris2, len(both2))), 0.0005, groups2)
check("one to one: one rim vertex at most takes the other mesh's vertex", int((ids2[3:] == 0).sum()) <= 1,
      str(ids2))
h2 = P.Skin(both2, tris2, groups2, 0.0005)
mid = (hole[3] + hole[4]) / 2
s2, amb2 = measure(h2, np.array([mid + (0, 0, 0.001)]))
check("a hole beside another mesh's open vertex stays open: its edge midpoint is ambiguous", amb2[0],
      f"open edges {h2.edges.sum()}, ambiguous {amb2}")

# --- the side at a fold: a point above the inside of a face is outside, however its neighbours bend
# (each edge of the middle face carries a flap folded back under it, so its vertex normals point down)
fold = np.array([(0, 0, 0), (1, 0, 0), (0.5, 1, 0), (0.5, 0.6, -0.1), (0.251, 0.167, -0.1), (0.749, 0.167, -0.1)])
fold_tris = np.array([(0, 1, 2), (1, 0, 3), (2, 1, 4), (0, 2, 5)])
f = P.Skin(fold, fold_tris, np.zeros(6), 1e-9)
vn = f.vertex_normals[:3] / np.linalg.norm(f.vertex_normals[:3], axis=1, keepdims=True)
check("folded patch: the middle face's vertex normals point down (where interpolating them fails)",
      (vn[:, 2] < 0).all(), str(vn[:, 2].round(3)))
s, amb = measure(f, np.array([(0.5, 0.35, 0.002), (0.5, 0.35, -0.002)]))
check("folded patch: 2 mm above the middle face is outside, 2 mm below it inside", s[0] > 0 > s[1]
      and np.allclose(np.abs(s), 2.0), str(s.round(4)))

# --- crossing polygons: a quad counts only if none of its four vertices is under the skin
quad_tris = np.array([(0, 1, 2), (0, 2, 3)])
polys = np.array([0, 0])
check("a quad crossing with its 4 vertices clear is counted", P.crossing_polygons(quad_tris, polys,
      np.ones(4, bool), [0]) == {0})
check("a quad whose 4th vertex is under isn't, even if the crossing triangle's are clear",
      P.crossing_polygons(quad_tris, polys, np.array([True, True, True, False]), [0]) == set())

# --- the tally over frames
t = P.Tally()
t.add("G", 1, np.array([1.0, 2.0]), np.zeros(2, bool), np.zeros((2, 3)))
t.add("G", 2, np.array([-3.0, 2.0]), np.zeros(2, bool), np.array([(0, 0, 0), (1, 1, 1)]), {7})
check("tally: under at any frame, the deepest with its frame and place", t.totals() == {
      "vertices": 2, "under": 1, "ambiguous": 0, "crossing_faces": 1} and t.worst["frame"] == 2
      and t.worst["depth"] == 3.0 and t.worst["vertex"] == 0, str(t.worst))
try:
    t.add("G", 3, np.array([-5.0, -5.0, -5.0]), np.zeros(3, bool), np.zeros((3, 3)))
    raised = False
except ValueError:
    raised = True
check("tally: a mesh whose vertex count changes between frames is refused", raised and t.worst["depth"] == 3.0)

# --- colours
s = np.array([3.0, -0.005, -2.5, -10.0, -4.0])
amb = np.array([False, False, False, False, True])
c = P.ramp(s, amb, 5.0)
check("colours: above and just under (noise) are blue-grey", np.allclose(c[:2, :3], (0.3, 0.4, 0.55)))
check("colours: halfway is orange, full depth and beyond red", np.allclose(c[2, :3], (1, 0.45, 0))
      and np.allclose(c[3, :3], (1, 0, 0)))
check("colours: ambiguous is magenta; alpha 1", np.allclose(c[4, :3], (0.9, 0.1, 0.9)) and (c[:, 3] == 1).all())


class FakeAttr:
    def __init__(self, values, domain="POINT", data_type="FLOAT_COLOR"):
        self.values, self.domain, self.data_type = np.asarray(values, np.float32).ravel(), domain, data_type
        self.data = self

    def __len__(self):
        return len(self.values) // 4

    def foreach_get(self, _name, out):
        out[:] = self.values


class FakeMesh(dict):
    def __init__(self, attrs, record):
        super().__init__({P.PROP_COLOURS: record} if record else {})
        self.color_attributes = attrs


ours = FakeAttr(c)
check("ownership: the recorded point float layer is the report's", P.owned_colours(FakeMesh({"L": ours}, "L")) is ours)
painted = c.copy()
painted[2] = (0.11, 0.22, 0.33, 1.0)
check("ownership: painted over or with vertices added, deleted or interpolated, it stays the report's",
      all(P.owned_colours(FakeMesh({"L": FakeAttr(v)}, "L")) is not None
          for v in (painted, c[1:], np.vstack([c, (c[0] + c[3]) / 2]), np.vstack([c, np.ones((3, 4))]))))
check("ownership: a corner or byte layer of that name is someone else's",
      P.owned_colours(FakeMesh({"L": FakeAttr(c, "CORNER")}, "L")) is None
      and P.owned_colours(FakeMesh({"L": FakeAttr(c, "POINT", "BYTE_COLOR")}, "L")) is None)
check("ownership: no record, or the recorded layer gone: none", P.owned_colours(FakeMesh({"L": ours}, "")) is None
      and P.owned_colours(FakeMesh({}, "L")) is None)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
