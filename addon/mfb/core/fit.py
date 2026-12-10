"""Fit Report maths: which head vertices count as the face, and what the distances to a reference surface add up
to. No bpy: the surface queries are in blender/fit_report.py.

The face region is defined on the head's own topology, through its UVs. Every MetaHuman head shares one UV layout
(the face in the middle, the ears at the sides, the neck at the bottom), and UVs don't change when the head is
reshaped, scaled or moved. So the same vertices are measured on every character, and before and after an edit.
"""

from __future__ import annotations

import hashlib

import numpy as np

# The face, from the forehead to under the chin, between the ears, as an ellipse in the head's UV space (u right,
# v up): some 13,000 of LOD 0's 24,049 vertices.
FACE_UV_CENTRE = (0.5, 0.53)
FACE_UV_RADII = (0.25, 0.28)

COLOUR_ATTR = "MFB Fit Distance"        # the head's colour attribute showing the distances
PROP_COLOURS = "mfb_fit_colours"        # on a mesh: the name of the colour attribute the Fit Report made there, the
                                        # only one it replaces or removes (and Export to Unreal leaves out)
PROP_COLOURS_SUM = "mfb_fit_colours_sum"    # and a digest of the colours it wrote there


def colours_digest(attr) -> str:
    """A digest of a colour attribute's values (float RGBA)."""
    values = np.zeros(len(attr.data) * 4, np.float32)
    attr.data.foreach_get("color", values)
    return hashlib.sha1(values.tobytes()).hexdigest()


def owned_colours(me):
    """The colour attribute the Fit Report made on a mesh (bpy Mesh, or anything shaped like one), or None: the
    one its record names, if that is still a point float colour holding the colours the report wrote. A layer of
    the user's made since under that name, or one painted over, is not it."""
    name = me.get(PROP_COLOURS)
    attr = me.color_attributes.get(name) if name else None
    if attr is None or attr.domain != "POINT" or attr.data_type != "FLOAT_COLOR":
        return None
    if me.get(PROP_COLOURS_SUM) != colours_digest(attr):
        return None
    return attr


def face_region(n_positions: int, uvs, layout_positions, layout_uvs, faces) -> np.ndarray:
    """A bool per vertex (position): True when one of its corners' UVs lies in the face ellipse. A vertex on a UV
    seam has several UVs; any of them inside counts."""
    if not faces:
        return np.zeros(n_positions, bool)
    corners = np.concatenate(faces)
    uv = np.asarray(uvs, np.float64)[np.asarray(layout_uvs)[corners]]
    (cu, cv), (ru, rv) = FACE_UV_CENTRE, FACE_UV_RADII
    inside = ((uv[:, 0] - cu) / ru) ** 2 + ((uv[:, 1] - cv) / rv) ** 2 <= 1.0
    out = np.zeros(n_positions, bool)
    np.logical_or.at(out, np.asarray(layout_positions)[corners][inside], True)
    return out


def summary(distances_mm) -> dict:
    """Median, 90th percentile (linear interpolation), maximum and count of some distances in mm."""
    d = np.asarray(distances_mm, np.float64)
    if not len(d):
        raise ValueError("no distances to summarise")
    return {"median_mm": float(np.median(d)), "p90_mm": float(np.percentile(d, 90)),
            "max_mm": float(d.max()), "count": int(len(d))}


def ramp(distances_mm, full_mm: float) -> np.ndarray:
    """RGBA colours (float, linear) for distances: blue at 0, through green and yellow, red at `full_mm` and
    beyond. NaN (a vertex not measured) is grey."""
    d = np.asarray(distances_mm, np.float64)
    t = np.clip(d / max(float(full_mm), 1e-9), 0.0, 1.0)
    stops = np.array([[0.0, 0.1, 1.0], [0.0, 0.9, 0.2], [1.0, 0.9, 0.0], [1.0, 0.05, 0.0]])
    x = np.nan_to_num(t, nan=0.0) * (len(stops) - 1)
    i = np.minimum(x.astype(int), len(stops) - 2)
    f = (x - i)[:, None]
    rgb = stops[i] * (1 - f) + stops[i + 1] * f
    rgb[np.isnan(d)] = 0.35
    return np.concatenate([rgb, np.ones((len(d), 1))], axis=1).astype(np.float32)
