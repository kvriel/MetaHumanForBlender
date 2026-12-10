"""Fit Report maths (core/fit.py): the face region, the summary, the colour ramp.

python tests/fit_core_test.py [<head.dna> [<another head.dna>]]

With head DNAs, it also checks the face region on their LOD 0 meshes, and that two heads get the same vertices.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _plainpath  # noqa: E402,F401  (mfb.dna / mfb.core without Blender)
from mfb.core import fit as F  # noqa: E402
from mfb.core.space import _BLENDER_DIRECTION  # noqa: E402

results = []


def check(label, cond, detail=""):
    results.append(bool(cond))
    print(f"[{'PASS' if cond else 'FAIL'}] {label}{' - ' + str(detail) if detail != '' else ''}")


# --- face_region on a small mesh: two quads, four UVs each, and a vertex on a seam
#   positions 0..5; quad A uses positions 0 1 4 3, quad B 1 2 5 4
uvs = np.array([[0.5, 0.53], [0.6, 0.6], [0.95, 0.53], [0.5, 0.95],     # centre, inside, outside, outside
                [0.05, 0.05], [0.7, 0.5]], np.float32)                  # outside, inside
layout_positions = np.array([0, 1, 4, 3, 1, 2, 5, 4], np.uint32)
layout_uvs = np.array([0, 1, 4, 3, 2, 2, 5, 4], np.uint32)               # position 1 has UV 1 in A, UV 2 in B
faces = [np.array([0, 1, 2, 3], np.uint32), np.array([4, 5, 6, 7], np.uint32)]
got = F.face_region(6, uvs, layout_positions, layout_uvs, faces)
check("face region: vertices whose UV is in the ellipse", got.tolist() == [True, True, False, False, False, True],
      got.tolist())
check("a vertex on a UV seam counts when one of its UVs is inside", got[1])
check("no faces: no region", not F.face_region(3, uvs, layout_positions, layout_uvs, []).any())
(cu, cv), (ru, rv) = F.FACE_UV_CENTRE, F.FACE_UV_RADII
edge = np.array([[cu + ru * 0.999, cv], [cu + ru * 1.001, cv], [cu, cv + rv * 0.999], [cu, cv - rv * 1.001]])
lay = np.arange(4, dtype=np.uint32)
got = F.face_region(4, edge, lay, lay, [lay])
check("the ellipse's edge: just inside counts, just outside doesn't", got.tolist() == [True, False, True, False],
      got.tolist())

# --- summary
s = F.summary(np.arange(11.0))
check("summary: median, p90, max, count", (s["median_mm"], s["p90_mm"], s["max_mm"], s["count"]) == (5.0, 9.0, 10.0,
                                                                                                   11), s)
try:
    F.summary([])
    check("summary of nothing is refused", False)
except ValueError:
    check("summary of nothing is refused", True)

# --- ramp
c = F.ramp(np.array([0.0, 10.0, 25.0, np.nan, 5.0]), 10.0)
check("ramp: blue at 0, red at the full distance and beyond, grey when not measured, opaque",
      c[0, 2] > 0.9 and c[0, 0] < 0.1 and c[1, 0] > 0.9 and c[1, 2] < 0.1 and np.array_equal(c[1], c[2])
      and np.allclose(c[3, :3], 0.35) and np.all(c[:, 3] == 1.0), c.round(2).tolist())
check("ramp: halfway is between green and yellow", c[4, 1] > 0.8 and c[4, 2] < 0.2, c[4].round(2).tolist())

# --- real heads
regions = []
for path in sys.argv[1:3]:
    from mfb.dna.reader import read_dna
    d = read_dna(path, blend_shapes=False, meshes={0})
    m = d.meshes[0]
    r = F.face_region(len(m.positions), m.uvs, m.layout_positions, m.layout_uvs, m.faces)
    regions.append(r)
    # the file's declared axes, as Blender directions (X across, -Y front, Z up), even a left-handed file's
    b = m.positions.astype(np.float64) @ np.array([_BLENDER_DIRECTION[a] for a in d.descriptor.coordinate_system],
                                                  np.float64)
    up, front, across = b[:, 2], -b[:, 1], b[:, 0]
    level = (up >= up[r].min()) & (up <= up[r].max())                       # the head at the region's heights
    width = np.ptp(across[level])                                           # ears included
    # in a MetaHuman head, the region is the front of the face, between the ears
    check(f"{Path(path).name}: the face region holds {r.sum()} of {len(r)} vertices", 12000 < r.sum() < 14500)
    check("  in front of the ears: its vertices are in the front 60% of the head's depth",
          np.percentile(front[r], 1) > front.min() + 0.4 * (front.max() - front.min()),
          f"1st percentile at {(np.percentile(front[r], 1) - front.min()) / np.ptp(front):.2f}")
    check("  between the ears: under 85% of the head's width at its heights",
          np.ptp(across[r]) < 0.85 * width, f"{np.ptp(across[r]) / width:.2f}")
if len(regions) == 2:
    check("two heads: the same vertices", np.array_equal(regions[0], regions[1]))

print(f"{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
