"""Left-handed DNA files, read as their right-handed mirror image and written back as they were.

Some DNA files declare a left-handed coordinate system, such as ('left', 'down', 'front') in files Unreal exports
from an assembled MetaHuman. The rest of the add-on works in a right-handed one, where a joint frame is a
rotation that an edit bone can hold. So read_dna mirrors such a file in memory along the DNA's second axis
(M = diag(1, -1, 1)) and declares that axis the other way: the result describes the same character in a
right-handed system, as the DNA SDK's coordinate conversion does.

Under M:
- translations, vertex positions, normals and blend shape deltas negate their second component;
- a rotation R becomes M R M: its X and Z Euler angles negate (M Rz Ry Rx M = Rz' Ry Rx' with the X and Z
  angles negated, so the XYZ order is kept);
- a joint quaternion (x, y, z, w) becomes (-x, y, -z, w), so the raw controls RigLogic binds as a joint's
  quaternion ('joint.qx' .. 'joint.qw', all four present) change sign on x and z: the RBF pose targets on them
  negate, and so does a joint group's column on one (a joint group entry negates when exactly one of its output
  attribute, ty / rx / rz, and its input, qx / qz, changes sign);
- twist and swing setups store no rotation, and their X / Y / Z axes are axes of M, so they keep their data;
- scales, skin weights, UVs and the other controls don't change.

An RBF pose gated by a joint quaternion's x or z, or adding into one, has its output weight negated once per such
control. A file whose PSDs, blend shapes, animated maps or GUI-to-raw table read or write a joint quaternion
directly can't be mirrored by changing signs (PSDs multiply their inputs, the others are tables of their own), and
is refused, on reading and on writing an edited DNA (MetaHuman files only read quaternions in RBF solvers, twist /
swing and joint groups). The ML behavior isn't evaluated by the add-on: it keeps the file's data and is written
back as is.

Rotation signs: a DNA 2.7+ file declares a sign per Euler axis ('dsce'; Unreal's Default axes use -, -, +). An
angle the file stores is the actual angle times its axis's sign (tdm's euler_to_quat), so the neutral rotations and
joint group rotation outputs of a negative axis are negated on reading, and back on writing; quaternions carry no
such sign.

Face winding: the add-on expects faces counter-clockwise around their outward normal. A DNA 2.7+ file declares its
winding (the 'dsce' layer); a mirror turns it the other way (Unreal keeps the corner order and declares CW in
('left', 'down', 'front')). An older left-handed file declares none: each mesh's winding is compared with its own
stored normals after the mirror, and a mesh that can't tell (no normals) keeps its corner order, as Unreal's
conversion does. A mesh whose faces end up clockwise has each face's corner list reversed, and remembers it
(Mesh.faces_reversed), so writing reverses it back.

Every step flips sign bits or reverses lists, so applying it twice gives the original bytes: write_dna turns a DNA
back to its file's form before writing and again after, and an unedited file writes back byte-identical. A step
can't fail half-way (a sign flip is one bitwise operation on the array, refused before it starts if the array is
read-only), and a step that fails undoes the steps before it, so the DNA in memory is never left half mirrored.
"""
from __future__ import annotations

import numpy as np

from .reader import DNAError

# where each DNA direction id points in a right-handed frame (left, right, up, down, front, back)
_VECTORS = ((1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1), (0, -1, 0), (0, 1, 0))
FLIPPED_AXIS = 1                    # the DNA axis the mirror turns around
_NEGATED_ATTRS = (1, 3, 5)          # joint attributes (tx ty tz rx ry rz sx sy sz) that change sign: ty, rx, rz
CCW, CW = 0, 1                      # face winding values of the 'dsce' layer


def handedness(axis_ids) -> int:
    """+1 for a right-handed set of axes, -1 for a left-handed one, 0 when two axes are parallel."""
    try:
        m = np.array([_VECTORS[int(a)] for a in axis_ids], np.float64)
    except (IndexError, ValueError):
        return 0
    return int(round(np.linalg.det(m)))


def quaternion_controls(dna) -> np.ndarray:
    """A bool per raw control: True for the x or z of a joint quaternion RigLogic binds (a joint with all four of
    'joint.qx', '.qy', '.qz' and '.qw'; core/riglogic.py binds them the same way)."""
    names = dna.definition.raw_control_names if dna.definition else []
    quat: dict[str, list[int]] = {}
    for i, n in enumerate(names):
        joint, _, attr = n.rpartition(".")
        if joint and attr in ("qx", "qy", "qz", "qw"):
            quat.setdefault(joint, [-1, -1, -1, -1])["xyzw".index(attr[1])] = i
    out = np.zeros(len(names), bool)
    for x, _, z, _ in (idx for idx in quat.values() if min(idx) >= 0):
        out[[x, z]] = True
    return out


def _control_signs(indices, negated: np.ndarray) -> np.ndarray:
    idx = np.asarray(indices, np.int64)
    out = np.ones(len(idx), np.float32)
    if len(negated) and len(idx):
        inside = (idx >= 0) & (idx < len(negated))
        out[inside & negated[np.clip(idx, 0, len(negated) - 1)]] = -1
    return out


def check_mirrorable(dna) -> None:
    """Raise DNAError if a stage other than RBF solvers, twist / swing and joint groups reads or writes the x or z
    of a joint quaternion."""
    negated = quaternion_controls(dna)
    if not negated.any():
        return
    quat = np.nonzero(negated)[0]
    stages = []
    if (b := dna.behavior) is not None:
        stages += [("correctives (PSDs)", b.psd_columns), ("blend shapes", b.blend_shape_inputs),
                   ("animated maps", b.animated_maps.input_indices),
                   ("the GUI-to-raw table", b.gui_to_raw.output_indices)]
    for label, indices in stages:
        if np.isin(np.asarray(indices), quat).any():
            raise DNAError(f"{dna.path.name} declares left-handed axes and its {label} use a joint quaternion "
                           "directly: it can't be converted to right-handed axes")


def _negate(array: np.ndarray, index) -> None:
    """Negate array[index] by flipping the sign bit of each value (in the array's own byte order): exact for every
    value (-0, NaN), and no floating point operation that could raise half-way. Arrays are floats (_as_floats)."""
    if array.dtype.kind != "f":
        raise TypeError(f"can't negate an array of {array.dtype}")
    bits = array.view(np.dtype(f"u{array.itemsize}").newbyteorder(array.dtype.byteorder))
    bits[index] ^= bits.dtype.type(1 << (8 * array.itemsize - 1))


def _as_floats(dna) -> list:
    """The float32 copies to put, while the DNA is written, in place of the arrays the steps change that an edit
    left in another number type: negating them is then exact (an integer minimum has no positive), and they hold
    what the writer, which stores float32, would have written. Returns (object, attribute, original, copy) for
    each, and changes nothing: every copy is made before any is put in, so that one failing leaves the DNA as it
    was."""
    replaced = []

    def fix(obj, attr):
        a = getattr(obj, attr)
        if isinstance(a, np.ndarray) and a.dtype.kind != "f":
            replaced.append((obj, attr, a, a.astype(np.float32)))
    if dna.definition is not None:
        fix(dna.definition, "neutral_translations")
        fix(dna.definition, "neutral_rotations")
    for g in dna.behavior.joint_groups if dna.behavior is not None else []:
        fix(g, "values")
    for m in dna.meshes:
        if m is not None:
            fix(m, "positions"), fix(m, "normals")
            for t in m.blend_shapes:
                fix(t, "deltas")
    for sv in dna.rbf.solvers if dna.rbf is not None else []:
        fix(sv, "raw_control_values")
    for p in dna.rbf_ext.poses if getattr(dna, "rbf_ext", None) is not None else []:
        fix(p, "output_control_weights")
    return replaced


def _steps(dna, mirror: bool):
    """The steps between the DNA as the file holds it and as the add-on holds it (the mirror only if `mirror`),
    each changing one thing and undoing itself when run again."""
    steps = []

    def negate(array, index):
        return lambda: _negate(array, index)

    signs = tuple(getattr(dna, "rotation_signs", (1, 1, 1)))
    negative = [a for a in range(3) if signs[a] < 0]
    if negative:
        if dna.definition is not None:
            steps.append(negate(dna.definition.neutral_rotations, (slice(None), negative)))
        if dna.behavior is not None:
            for g in dna.behavior.joint_groups:
                rows = np.isin(np.asarray(g.output_indices) % 9, [3 + a for a in negative])
                if g.values.size and rows.any():
                    steps.append(negate(g.values, rows))

    if mirror:
        def descriptor():
            ids = list(dna.descriptor.axis_ids)
            ids[FLIPPED_AXIS] ^= 1                           # left<->right, up<->down, front<->back
            dna.descriptor.axis_ids = tuple(ids)
        steps.append(descriptor)
        d = dna.definition
        if d is not None:
            steps += [negate(d.neutral_translations, (slice(None), 1)),
                      negate(d.neutral_rotations, (slice(None), [0, 2]))]
        negated = quaternion_controls(dna)
        if dna.behavior is not None:
            for g in dna.behavior.joint_groups:
                rows = np.where(np.isin(np.asarray(g.output_indices) % 9, _NEGATED_ATTRS), -1, 1)
                flip = np.outer(rows, _control_signs(g.input_indices, negated)) < 0
                if g.values.size and flip.any():
                    steps.append(negate(g.values, flip))
        for m in dna.meshes:
            if m is not None:
                steps += [negate(m.positions, (slice(None), 1)), negate(m.normals, (slice(None), 1))]
                steps += [negate(t.deltas, (slice(None), 1)) for t in m.blend_shapes]
        if dna.rbf is not None:
            for s in dna.rbf.solvers:
                k = len(s.raw_control_indices)
                cols = _control_signs(s.raw_control_indices, negated) < 0
                if k and cols.any() and len(s.raw_control_values) % k == 0:
                    flip = np.zeros((len(s.raw_control_values) // k, k), bool)
                    flip[:, cols] = True
                    steps.append(negate(s.raw_control_values, flip.ravel()))
        if getattr(dna, "rbf_ext", None) is not None:
            for p in dna.rbf_ext.poses:
                # output = weight * solver weight * product of the gates, added into each output control
                gate = np.prod(_control_signs(p.input_control_indices, negated))
                flip = gate * _control_signs(p.output_control_indices, negated) < 0
                if len(p.output_control_weights) == len(flip) and flip.any():
                    steps.append(negate(p.output_control_weights, flip))
    for m in dna.meshes:
        if m is not None and m.faces_reversed:
            def faces(mesh=m):
                mesh.faces = [f[::-1].copy() for f in mesh.faces]
            steps.append(faces)
    return steps


def _run(steps) -> None:
    """Run the steps, all or nothing: an exception undoes the steps already run."""
    done = []
    try:
        for step in steps:
            step()
            done.append(step)
    except BaseException:
        for step in reversed(done):
            step()
        raise


def _area_vectors(m) -> tuple[np.ndarray, np.ndarray]:
    """Per face: its area vector from the whole polygon (Newell), and the sum of its corners' stored normals."""
    faces = [np.asarray(f, np.int64) for f in m.faces]
    lengths = np.array([len(f) for f in faces], np.int64)
    if not len(faces) or not lengths.sum():
        return np.zeros((0, 3)), np.zeros((0, 3))
    corners = np.concatenate(faces)
    face_of = np.repeat(np.arange(len(faces)), lengths)
    start = np.repeat(np.cumsum(lengths) - lengths, lengths)
    nxt = np.arange(len(corners)) + 1
    last = nxt == start + lengths[face_of]
    nxt[last] = start[last]
    lp, ln = np.asarray(m.layout_positions, np.int64), np.asarray(m.layout_normals, np.int64)
    p = np.asarray(m.positions, np.float64)[lp[corners]]
    area = np.zeros((len(faces), 3))
    np.add.at(area, face_of, np.cross(p, p[nxt]))
    normal = np.zeros((len(faces), 3))
    np.add.at(normal, face_of, np.asarray(m.normals, np.float64)[ln[corners]])
    return area, normal


def _winding_vote(m) -> bool | None:
    """True if most faces' winding points against the mesh's stored normals, False if most agree, None if the
    mesh can't tell (no faces, no normals, a tie or layouts out of range)."""
    if not len(m.faces) or not len(m.normals) or not len(m.positions):
        return None
    try:
        area, normal = _area_vectors(m)
    except IndexError:
        return None
    dots = np.einsum("ij,ij->i", area, normal)
    against, along = int((dots < 0).sum()), int((dots > 0).sum())
    return None if against == along else against > along


def prepare_on_read(dna, winding: int | None = None) -> None:
    """Bring a freshly read DNA to the form the add-on works with, in place: rotations with positive signs, the
    right-handed mirror of a left-handed file, faces counter-clockwise. `winding`: the face winding the file
    declares ('dsce'), if any; dna.rotation_signs holds the rotation signs it declares."""
    left = dna.descriptor is not None and handedness(dna.descriptor.axis_ids) < 0
    if left:
        check_mirrorable(dna)
    _run(_steps(dna, mirror=left))
    dna.mirrored = left
    for m in dna.meshes:
        if m is None:
            continue
        if winding is not None:
            reverse = (winding == CW) != left            # a mirror turns the declared winding the other way
        else:
            reverse = left and bool(_winding_vote(m))     # an older file: its normals tell (none: keep)
        if reverse:
            m.faces = [f[::-1].copy() for f in m.faces]
            m.faces_reversed = True


class as_written:
    """`with as_written(dna):` the DNA as its file holds it (left-handed again, with its own rotation signs and face
    winding, if it was read otherwise), and as the add-on holds it once the block ends, even if it raised."""

    def __init__(self, dna):
        self.dna = dna
        self.mirror = bool(getattr(dna, "mirrored", False)) and dna.descriptor is not None

    def __enter__(self):
        if self.mirror:
            check_mirrorable(self.dna)       # an edit may have made it something the reader would refuse
        signs = tuple(getattr(self.dna, "rotation_signs", (1, 1, 1)))
        self.replaced = _as_floats(self.dna) if self.mirror or min(signs) < 0 else []   # nothing to negate otherwise
        for obj, attr, _original, copy in self.replaced:
            setattr(obj, attr, copy)
        try:
            _run(_steps(self.dna, self.mirror))
        except BaseException:
            self._put_back()
            raise
        return self.dna

    def __exit__(self, *exc):
        try:
            _run(_steps(self.dna, self.mirror))
        finally:
            self._put_back()
        return False

    def _put_back(self):
        """The arrays _as_floats replaced go back as they were: writing changes nothing in memory."""
        for obj, attr, original, _copy in reversed(self.replaced):
            setattr(obj, attr, original)
        self.replaced = []
