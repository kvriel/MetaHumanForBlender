"""Left-handed copies of right-handed DNA files, for the handedness tests (#32).

Built independently of the add-on's conversion (mfb/dna/handedness.py): each quantity is mirrored as a matrix
(M R M for rotations, M v for vectors, the conjugated quaternion), and the sign each joint attribute and
quaternion control takes is derived from that.
"""
import struct
from pathlib import Path

import numpy as np

from mfb.core.skeleton import euler_to_matrix
from mfb.dna.reader import DIRECTIONS
from mfb.dna.writer import write_dna

M = np.diag([1.0, -1.0, 1.0])            # the reflection that turns ('left', 'up', 'front') into ('left', 'down', 'front')


def matrix_to_euler_xyz(r: np.ndarray) -> np.ndarray:
    """(N, 3, 3) R = Rz @ Ry @ Rx -> (N, 3) degrees."""
    y = np.arcsin(np.clip(-r[:, 2, 0], -1, 1))
    x = np.arctan2(r[:, 2, 1], r[:, 2, 2])
    z = np.arctan2(r[:, 1, 0], r[:, 0, 0])
    return np.degrees(np.column_stack((x, y, z)))


def quat_matrix(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def matrix_quat(r):
    w = np.sqrt(max(0.0, 1 + r[0, 0] + r[1, 1] + r[2, 2])) / 2
    return np.array([(r[2, 1] - r[1, 2]) / (4 * w), (r[0, 2] - r[2, 0]) / (4 * w), (r[1, 0] - r[0, 1]) / (4 * w), w])


eps = 1e-3
TRANS_SIGN = np.array([(M @ np.eye(3)[k])[k] for k in range(3)])
ROT_SIGN = np.array([np.sign(matrix_to_euler_xyz((M @ euler_to_matrix(np.eye(3)[k:k + 1] * eps)[0] @ M)[None])[0, k])
                     for k in range(3)])
QUAT_SIGN = np.array([np.sign(matrix_quat(M @ quat_matrix(np.r_[np.eye(3)[k] * np.sin(eps / 2), np.cos(eps / 2)]) @ M)[k])
                      for k in range(3)] + [1.0])
ATTR_SIGN = np.r_[TRANS_SIGN, ROT_SIGN, np.ones(3)]
OPPOSITE = {"left": "right", "right": "left", "up": "down", "down": "up", "front": "back", "back": "front"}


def control_signs(names, indices):
    """The sign each control takes: a joint quaternion's components (RigLogic binds 'joint.qx' .. '.qw' when all
    four are there) take QUAT_SIGN, any other control (joint groups also index PSD and RBF pose controls) keeps it."""
    parts = {}
    for n in names:
        joint, _, attr = n.rpartition(".")
        parts.setdefault(joint, set()).add(attr)
    out = []
    for c in indices:
        joint, _, attr = names[int(c)].rpartition(".") if int(c) < len(names) else ("", "", "")
        bound = joint and {"qx", "qy", "qz", "qw"} <= parts.get(joint, set())
        out.append(QUAT_SIGN["xyzw".index(attr[1])] if bound and attr in ("qx", "qy", "qz", "qw") else 1.0)
    return np.array(out)


def make_left(dna, dst: Path, turn_faces: bool, signs=None) -> Path:
    """Write `dna` (right-handed, read as it is) as the same character in ('left', 'down', 'front') axes.

    signs: also write the 'dsce' layer of DNA 2.7+, declaring these Euler rotation signs (an angle stored is the
    actual angle times its axis's sign) and the face winding (clockwise, as Unreal does, unless the faces are
    turned)."""
    desc = dna.descriptor
    axes = list(desc.coordinate_system)
    axes[1] = OPPOSITE[axes[1]]
    desc.axis_ids = tuple(DIRECTIONS.index(a) for a in axes)
    d = dna.definition
    d.neutral_translations[:] = d.neutral_translations @ M
    rot = M @ euler_to_matrix(d.neutral_rotations) @ M
    stored_sign = np.ones(3) if signs is None else np.asarray(signs, np.float64)
    d.neutral_rotations[:] = matrix_to_euler_xyz(rot) * stored_sign
    names = d.raw_control_names
    for g in dna.behavior.joint_groups:
        attr_sign = ATTR_SIGN * np.r_[np.ones(3), stored_sign, np.ones(3)]
        g.values[:] = g.values * np.outer(attr_sign[np.asarray(g.output_indices) % 9],
                                          control_signs(names, g.input_indices))
    for m in dna.meshes:
        if m is None:
            continue
        m.positions[:] = m.positions @ M
        m.normals[:] = m.normals @ M
        for t in m.blend_shapes:
            t.deltas[:] = t.deltas @ M
        if turn_faces:
            m.faces = [f[::-1].copy() for f in m.faces]
    for s in dna.rbf.solvers if dna.rbf else []:
        k = len(s.raw_control_indices)
        v = s.raw_control_values.reshape(-1, k)
        v[:] = v * control_signs(names, s.raw_control_indices)
    for p in dna.rbf_ext.poses if getattr(dna, "rbf_ext", None) else []:
        gate = np.prod(control_signs(names, p.input_control_indices))
        p.output_control_weights[:] = p.output_control_weights * gate * control_signs(names, p.output_control_indices)
    if signs is not None:
        dna.layer_order = [e for e in dna.layer_order if e[0] != "dsce"] + [("dsce", 1 << 16)]
        dna.raw_layers["dsce"] = struct.pack(">I3iB", 0, *signs, 0 if turn_faces else 1)
    write_dna(dna, dst)
    return dst
