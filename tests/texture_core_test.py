"""Transfer Texture maths (core/texture.py), plain Python + numpy, no DNA.

python tests/texture_core_test.py
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _plainpath  # noqa: E402,F401  (mfb.dna / mfb.core without Blender)
from mfb.core import texture as T  # noqa: E402

FAILS = 0


def check(label, cond, detail=""):
    global FAILS
    print(f"[{'PASS' if cond else 'FAIL'}] {label}{' - ' + str(detail) if not (isinstance(detail, str) and detail == '') else ''}")
    FAILS += 0 if cond else 1


# --- feather: a strip of 21 vertices, the first 10 in the region
n = 21
edges = np.array([(i, i + 1) for i in range(n - 1)])
w = (np.arange(n) < 10).astype(float)
f = T.feather(w, edges, 3)
check("feather keeps weights within 0..1", f.min() >= 0 and f.max() <= 1, (f.min(), f.max()))
check("feather leaves the far inside at 1 and the far outside at 0", f[0] > 0.999 and f[-1] < 1e-3, (f[0], f[-1]))
check("feather makes the border a ramp, not a step", np.abs(np.diff(f)).max() < 0.5 and 0.2 < f[9] < 0.95
      and 0.05 < f[10] < 0.8, np.round(f[6:14], 3).tolist())
check("feather decreases across the border", bool(np.all(np.diff(f) <= 1e-12)), np.round(f, 3).tolist())
check("0 rings changes nothing", np.array_equal(T.feather(w, edges, 0), w))
check("no edges changes nothing", np.array_equal(T.feather(w, np.zeros((0, 2), int), 5), w))

# --- colour
x = np.linspace(0, 1, 101, dtype=np.float32)
check("sRGB -> linear -> sRGB round trip", np.allclose(T.linear_to_srgb(T.srgb_to_linear(x)), x, atol=1e-5))
check("sRGB 0.5 is linear 0.214", abs(float(T.srgb_to_linear(np.float32(0.5))) - 0.21404) < 1e-4)

# --- resample
img = np.zeros((4, 4, 3), np.float32)
img[:, 2:] = 1.0
check("resample to the same size changes nothing", T.resample(img, 4, 4) is img or
      np.array_equal(T.resample(img, 4, 4), img))
up = T.resample(img, 8, 8)
check("resample up keeps the two halves", up.shape == (8, 8, 3) and np.allclose(up[:, :3], 0) and
      np.allclose(up[:, 5:], 1), up[0, :, 0].round(2).tolist())
flat = np.full((3, 5, 3), 0.3, np.float32)
check("resample of a flat image stays flat", np.allclose(T.resample(flat, 16, 7), 0.3))

# --- compose
h = w_ = 8
transferred = np.zeros((h, w_, 3), np.float32)
transferred[...] = (0.8, 0.1, 0.1)                  # red paint
transferred[0:2, 0:2] = 0.0                         # black eyebrows, a ray hit them
base = np.full((h, w_, 3), 0.5, np.float32)          # the MetaHuman map
coverage = np.ones((h, w_), np.float32)
coverage[6:, 6:] = 0.0                               # a hole: no ray hit
region = np.ones((h, w_), np.float32)
region[:, 4:] = 0.0                                  # the right half isn't wanted
island = np.ones((h, w_), np.float32)
island[7, :] = 0.0                                   # one row outside the UV islands
rgb, stats = T.compose(transferred, base, coverage, region, island)
check("black paint a ray hit stays black", np.allclose(rgb[0:2, 0:2], 0.0), rgb[0, 0])
check("red paint in the region shows", np.allclose(rgb[3, 1], (0.8, 0.1, 0.1)), rgb[3, 1])
check("outside the region, the base colour shows", np.allclose(rgb[3, 5], 0.5), rgb[3, 5])
check("a hole shows the base colour", np.allclose(rgb[6, 6], 0.5), rgb[6, 6])
region2 = region.copy()
region2[:, 3] = 0.5
rgb2, _ = T.compose(transferred, base, coverage, region2, island)
check("a feathered region mixes the two", np.allclose(rgb2[3, 3], (0.65, 0.3, 0.3)), rgb2[3, 3])
want_uv = 100.0 * ((coverage > 0.5) & (island > 0.5)).sum() / (island > 0.5).sum()
check("coverage is a percentage of the UV islands", abs(stats["uv_percent"] - want_uv) < 1e-6
      and stats["texels"] == 56, stats)
check("all of the region a ray could reach was hit", abs(stats["region_percent"] - 100.0) < 1e-6, stats)
dark = transferred.copy()
dark[...] = 0.0                                      # a source painted all black
_, sd = T.compose(dark, base, coverage, region, island)
check("coverage doesn't depend on the colour found", sd == stats, (sd, stats))
check("compose returns float32 RGB", rgb.dtype == np.float32 and rgb.shape == (h, w_, 3))

# --- pad: a 6 x 6 image, an island in the left 3 columns
img = np.zeros((6, 6, 3), np.float32)
img[:, :3] = (0.2, 0.4, 0.6)
img[:, 3:] = 9.0                                     # what lies outside the island
inside = np.zeros((6, 6), bool)
inside[:, :3] = True
p2 = T.pad(img, inside, 2)
check("pad keeps the island", np.array_equal(p2[:, :3], img[:, :3]))
check("pad extends the island 2 texels out", np.allclose(p2[:, 3:5], (0.2, 0.4, 0.6)), p2[0, :, 0].tolist())
check("pad leaves texels further out as they were", np.allclose(p2[:, 5], 9.0), p2[0, 5])
check("pad with no island changes nothing", np.array_equal(T.pad(img, np.zeros((6, 6), bool), 3), img))
two = np.zeros((1, 5, 3), np.float32)
two[0, 0], two[0, 4] = 1.0, 3.0
ins = np.array([[True, False, False, False, True]])
check("pad between two islands meets in the middle", np.allclose(T.pad(two, ins, 2)[0, :, 0], (1, 1, 2, 3, 3)),
      T.pad(two, ins, 2)[0, :, 0].tolist())

print(f"\n{'ALL PASS' if not FAILS else f'{FAILS} FAILED'}")
sys.exit(1 if FAILS else 0)
