"""Left-handed DNA files: read as their right-handed mirror, written back as they were (#32).
python tests/dna_handedness_test.py <SKM_Face.dna> <SKM_Body.dna> [--out <folder>] [--pair <left.dna> <right.dna>]...

Left-handed copies of right-handed files, ('left', 'up', 'front') -> ('left', 'down', 'front'), are built by
tests/_left_handed.py independently of the add-on's conversion, once with the faces turned to stay consistent with
their normals and once without. Each copy must read back as the original and write back byte-identical.

--pair compares a real left-handed file with the same character in right-handed axes: Unreal's export of the
archetype's SKM_Face.dna / SKM_Body.dna, imported as "MetaHuman Assembly Compatible" (Left, Down, Front) or "Default"
(Left, Front, Up; rotation signs -, -, +) and exported with Export DNA, against the archetype's own file. Read, they
must describe the same thing within float tolerance once brought to the same axes (see comparable: Unreal leaves out
joint group rows of zeros, and converts each joint rotation delta as a rotation of its own). These files are Epic's
and never go into the repository.
"""
import argparse
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _plainpath  # noqa: E402,F401

import numpy as np  # noqa: E402

from mfb.core.skeleton import euler_to_matrix  # noqa: E402
from _left_handed import ATTR_SIGN, M, QUAT_SIGN, TRANS_SIGN, make_left  # noqa: E402
from mfb.dna import handedness  # noqa: E402
from mfb.dna.reader import DIRECTIONS, DNAError, JointGroup, Mesh, read_dna  # noqa: E402
from mfb.dna.writer import dna_bytes, layer_bytes, write_dna  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("face")
ap.add_argument("body")
ap.add_argument("--out")
ap.add_argument("--pair", nargs=2, action="append", default=[])
args = ap.parse_args()
results = []


def check(label, cond, detail=""):
    results.append(bool(cond))
    print(f"[{'PASS' if cond else 'FAIL'}] {label}{' - ' + detail if detail else ''}")


def read_as_stored(path, **kw):
    """The file's own numbers, without the add-on's conversion (axes, rotation signs, face winding)."""
    keep = handedness.prepare_on_read
    handedness.prepare_on_read = lambda dna, winding=None: None
    try:
        return read_dna(path, **kw)
    finally:
        handedness.prepare_on_read = keep


def joint_group_table(g) -> dict:
    rows, cols = np.nonzero(g.values)
    return {(int(g.output_indices[r]), int(g.input_indices[c])): float(g.values[r, c]) for r, c in zip(rows, cols)}


def basis(axes) -> np.ndarray:
    """Rows: where each DNA axis points, in a fixed right-handed frame."""
    return np.array([handedness._VECTORS[DIRECTIONS.index(a)] for a in axes], np.float64)


def comparable(dna, P) -> dict:
    """What a DNA read in memory describes, in other axes (P: from its axes to the others'): vectors turned by P,
    rotations conjugated (a joint group's rotation for each joint and control taken as a rotation of its own, as
    Unreal's conversion does), quaternion targets turned, so that two files in different axes compare."""
    out = {"neutral translations": dna.definition.neutral_translations @ P.T,
           "neutral rotations": P @ euler_to_matrix(dna.definition.neutral_rotations) @ P.T}
    for gi, g in enumerate(dna.behavior.joint_groups):
        vec = {}
        for r, o in enumerate(g.output_indices):
            j, attr = divmod(int(o), 9)
            for c, i in enumerate(g.input_indices):
                if g.values[r, c]:
                    vec.setdefault((j, int(i), attr // 3), np.zeros(3))[attr % 3] = g.values[r, c]
        for (j, i, kind), v in vec.items():
            if kind == 0:
                out[("joint group", gi, j, i, "t")] = P @ v
            elif kind == 1:
                out[("joint group", gi, j, i, "r")] = P @ euler_to_matrix(v[None])[0] @ P.T
            else:
                out[("joint group", gi, j, i, "s")] = np.abs(P) @ v
    for k, m in enumerate(dna.meshes):
        if m is not None:
            out[("mesh", k, "positions")] = m.positions @ P.T
            out[("mesh", k, "normals")] = m.normals @ P.T
            out[("mesh", k, "faces")] = np.concatenate(m.faces) if m.faces else np.zeros(0)
            out[("mesh", k, "face sizes")] = np.array([len(f) for f in m.faces])
            out[("mesh", k, "uvs")] = np.asarray(m.uvs, np.float64)       # not a direction: the same in any axes
            for layout in ("layout_positions", "layout_uvs", "layout_normals"):
                out[("mesh", k, layout)] = np.asarray(getattr(m, layout))
            for t, b in enumerate(m.blend_shapes):
                out[("mesh", k, "blend shape", t)] = b.deltas @ P.T
    names = dna.definition.raw_control_names
    for si, sv in enumerate(dna.rbf.solvers if dna.rbf else []):
        k = len(sv.raw_control_indices)
        v = sv.raw_control_values.reshape(-1, k).astype(np.float64).copy()
        cols = [names[int(c)] for c in sv.raw_control_indices]
        for c, n in enumerate(cols):
            if n.endswith(".qx"):
                v[:, c:c + 3] = v[:, c:c + 3] @ P.T          # x, y, z of one joint, in that order
        out[("rbf", si)] = v
    return out


def pair_differences(x, y, tol) -> list[str]:
    """Where two DNAs, in their own axes, describe different things (see comparable)."""
    a = comparable(x, np.eye(3))
    b = comparable(y, basis(x.descriptor.coordinate_system) @ basis(y.descriptor.coordinate_system).T)
    out = [f"{k}: only in one" for k in a.keys() ^ b.keys()
           if not (len(k) == 5 and np.allclose(a.get(k, b.get(k)), np.eye(3) if k[4] == "r" else 0, atol=tol))]
    for k in a.keys() & b.keys():
        if a[k].shape != b[k].shape or not np.allclose(a[k], b[k], rtol=0, atol=tol):
            out.append(str(k))
    return out


def differences(x, y, tol=0.0) -> list[str]:
    """Where two DNAs read in memory differ by more than tol (0: bit for bit, -0 aside)."""
    out = []

    def eq(a, b):
        a, b = np.asarray(a, np.float64), np.asarray(b, np.float64)
        return a.shape == b.shape and (np.array_equal(a, b) if tol == 0 else np.allclose(a, b, rtol=0, atol=tol))
    if x.descriptor.coordinate_system != y.descriptor.coordinate_system:
        out.append(f"axes {x.descriptor.coordinate_system} {y.descriptor.coordinate_system}")
    dx, dy = x.definition, y.definition
    for f in ("neutral_translations", "joint_parents"):
        if not eq(getattr(dx, f), getattr(dy, f)):
            out.append(f)
    rx, ry = euler_to_matrix(dx.neutral_rotations), euler_to_matrix(dy.neutral_rotations)
    if not (np.allclose(rx, ry, atol=max(tol, 1e-5)) if tol else np.array_equal(dx.neutral_rotations, dy.neutral_rotations)):
        out.append("neutral_rotations")
    for i, (g, h) in enumerate(zip(x.behavior.joint_groups, y.behavior.joint_groups)):
        if tol == 0:
            if not eq(g.values, h.values):
                out.append(f"joint group {i}")
            continue
        # another writer may leave out rows of zeros: compare the (output, input) -> value entries that aren't 0
        a, b = joint_group_table(g), joint_group_table(h)
        if a.keys() != b.keys() or any(abs(a[k] - b[k]) > tol for k in a):
            out.append(f"joint group {i}")
    for i, (m, n) in enumerate(zip(x.meshes, y.meshes)):
        if (m is None) != (n is None):
            out.append(f"mesh {i} decoded")
            continue
        if m is None:
            continue
        for f in ("positions", "normals", "uvs"):
            if not eq(getattr(m, f), getattr(n, f)):
                out.append(f"mesh {i} {f}")
        if len(m.faces) != len(n.faces) or not all(np.array_equal(a, b) for a, b in zip(m.faces, n.faces)):
            out.append(f"mesh {i} faces")
        if len(m.blend_shapes) != len(n.blend_shapes) or not all(
                eq(a.deltas, b.deltas) for a, b in zip(m.blend_shapes, n.blend_shapes)):
            out.append(f"mesh {i} blend shapes")
    if (x.rbf is None) != (y.rbf is None) or (x.rbf and not all(
            eq(a.raw_control_values, b.raw_control_values) for a, b in zip(x.rbf.solvers, y.rbf.solvers))):
        out.append("rbf")
    if (x.rbf_ext is None) != (y.rbf_ext is None) or (x.rbf_ext and not all(
            eq(a.output_control_weights, b.output_control_weights) for a, b in zip(x.rbf_ext.poses, y.rbf_ext.poses))):
        out.append("rbf pose weights")
    return out


tmp = tempfile.TemporaryDirectory(prefix="handedness_", dir=args.out, ignore_cleanup_errors=True)
out = Path(tmp.name)
try:
    check("the derived signs: ty, rx, rz, qx and qz change, the rest don't",
          list(ATTR_SIGN) == [1, -1, 1, -1, 1, -1, 1, 1, 1] and list(QUAT_SIGN) == [-1, 1, -1, 1],
          f"{ATTR_SIGN} {QUAT_SIGN}")
    check("handedness of axis sets", handedness.handedness((0, 2, 4)) == 1      # left up front
          and handedness.handedness((0, 3, 4)) == -1                            # left down front
          and handedness.handedness((0, 0, 0)) == 0)

    # the body, with a joint group driven straight by quaternion controls (none of Epic's files has one)
    body = read_dna(args.body)
    names = body.definition.raw_control_names
    qx, qz = names.index("calf_l.qx"), names.index("calf_l.qz")
    j = body.definition.joint_names.index("thigh_l")
    lods = np.full_like(body.behavior.joint_groups[0].lods, 3)
    body.behavior.joint_groups.append(JointGroup(lods, np.array([qx, qz], np.uint16),
                                                 np.array([j * 9, j * 9 + 1, j * 9 + 3], np.uint16),
                                                 np.array([[2, 1], [3, 1], [4, 1]], np.float32),
                                                 np.array([j], np.uint16)))
    # ... and an RBF pose gated by one (its output is multiplied by the gate)
    gated = body.rbf_ext.poses[0]
    gated.input_control_indices = np.array([qx], np.uint16)
    body_src = write_dna(body, out / "Body_qgroup.dna")

    for src in (Path(args.face), body_src):
        right = read_dna(src)
        check(f"{src.name}: the source is right-handed and read as it is",
              not right.mirrored and handedness.handedness(right.descriptor.axis_ids) == 1,
              str(right.descriptor.coordinate_system))
        for turn, signs, name in ((True, None, "turned"), (False, None, "kept"), (False, (-1, -1, 1), "signs")):
            tag = f"{src.name}, faces {'turned' if turn else 'kept'}" + (f", rotation signs {signs}" if signs else "")
            left_path = make_left(read_dna(src), out / f"{src.stem}_{name}.dna", turn, signs)
            stored = read_as_stored(left_path, geometry=False)
            check(f"{tag}: the copy declares left-handed axes",
                  stored.descriptor.coordinate_system == ("left", "down", "front"), str(stored.descriptor.coordinate_system))
            left = read_dna(left_path)
            diff = differences(left, right, tol=1e-4)
            check(f"{tag}: reads back as the right-handed original", left.mirrored and not diff, ", ".join(diff[:5]))
            raw = left_path.read_bytes()
            check(f"{tag}: written back byte-identical", dna_bytes(left) == raw)
            check(f"{tag}: writing leaves the DNA in memory as it was", not differences(left, read_dna(left_path)))
            for kw in ({"geometry": False}, {"blend_shapes": False}, {"meshes": {0}}):
                part = read_dna(left_path, **kw)
                check(f"{tag}: read with {kw}, written back byte-identical", dna_bytes(part) == raw)
            flags = [bool(m.faces_reversed) for m in left.meshes if m is not None]
            check(f"{tag}: the face winding vote (or declaration) turns back exactly the turned faces",
                  flags and all(f == turn for f in flags), f"{sum(flags)}/{len(flags)} meshes turned")

        # an edit made in memory lands in the file in the file's own axes
        left_path = out / f"{src.stem}_turned.dna"
        left = read_dna(left_path)
        moved = left.definition.neutral_translations.copy()
        moved[1] += np.float32([1.5, 2.5, -3.5])
        left.definition.neutral_translations[:] = moved
        rot = left.definition.neutral_rotations.copy()
        rot[1] += np.float32([10, 20, 30])
        left.definition.neutral_rotations[:] = rot
        edited = out / f"{src.stem}_edited.dna"
        write_dna(left, edited)
        back = read_dna(edited)
        stored = read_as_stored(edited, geometry=False)
        check(f"{src.name}: an edit is written in the file's axes and reads back as made",
              np.array_equal(back.definition.neutral_translations, moved)
              and np.array_equal(back.definition.neutral_rotations, rot)
              and np.array_equal(stored.definition.neutral_translations[1], moved[1] * np.float32(TRANS_SIGN))
              and np.allclose(euler_to_matrix(stored.definition.neutral_rotations[1:2]),
                              M @ euler_to_matrix(rot[1:2]) @ M, atol=1e-6))

    # the joint group on quaternion controls: in the file, the entries whose output and input both change
    # sign keep it; the others change it
    left = read_as_stored(out / "Body_qgroup_turned.dna", geometry=False)
    g = left.behavior.joint_groups[-1]
    check("a joint group on quaternion controls: each entry mirrored by its output and its input",
          np.array_equal(g.values, np.float32([[-2, -1], [3, 1], [4, 1]])), str(g.values.tolist()))
    right = read_dna(body_src, geometry=False)
    check("an RBF pose gated by a quaternion's x: its output weights are negated in the file",
          np.array_equal(left.rbf_ext.poses[0].output_control_weights, -right.rbf_ext.poses[0].output_control_weights)
          and np.array_equal(left.rbf_ext.poses[1].output_control_weights, right.rbf_ext.poses[1].output_control_weights))
    stored = read_as_stored(out / "Body_qgroup_signs.dna", geometry=False)
    mirrored = read_as_stored(out / "Body_qgroup_kept.dna", geometry=False)
    check("rotation signs (-1, -1, 1): the file stores X and Y Euler angles negated, Z as it is",
          np.allclose(stored.definition.neutral_rotations, mirrored.definition.neutral_rotations * np.float32([-1, -1, 1]),
                      atol=1e-4))

    # an exception while writing leaves the DNA in memory as it was
    left = read_dna(out / "Body_qgroup_turned.dna")
    axes, trans = left.descriptor.axis_ids, left.definition.neutral_translations.copy()
    faces0 = left.meshes[0].faces[0].copy()
    left.definition.neutral_rotations.flags.writeable = False
    try:
        dna_bytes(left)
        raised = False
    except ValueError:
        raised = True
    left.definition.neutral_rotations.flags.writeable = True
    check("a write that fails half-way leaves the DNA in memory untouched", raised and left.descriptor.axis_ids == axes
          and np.array_equal(left.definition.neutral_translations, trans)
          and np.array_equal(left.meshes[0].faces[0], faces0) and left.mirrored)

    # a sign flip is a bit flip: it can't raise half-way, even on a signalling NaN with float errors raised
    left = read_dna(out / "Body_qgroup_turned.dna", geometry=False)
    bits = left.definition.neutral_translations.view(np.uint32)
    bits[5, 1] = 0x7F800001                                    # a signalling NaN
    before = bits.copy()
    with np.errstate(all="raise"):
        data = dna_bytes(left)
    check("signs flip bit for bit (a NaN, float errors raised): written, and the DNA in memory unchanged",
          np.array_equal(bits, before) and data[:3] == b"DNA")

    # an edited array of another byte order or of integers is written with the right values
    for dtype, row in ((">f4", [1, 2, 3]), ("<f8", [1, 2, 3]), ("i4", [1, 2, 3]),
                       ("i1", [1, -128, 3]), ("i4", [1, -2 ** 31, 3])):
        left = read_dna(out / "Body_qgroup_kept.dna", geometry=False)
        t = left.definition.neutral_translations.astype(dtype)
        t[2] = row
        left.definition.neutral_translations = t
        path = write_dna(left, out / "Body_dtype.dna")
        back = read_dna(path, geometry=False).definition.neutral_translations[2]
        want = np.float32(row)
        check(f"an edited {np.dtype(dtype).str} array {row} is written in the file's axes and reads back as set, "
              "and stays the same array in memory",
              np.array_equal(back, want) and left.definition.neutral_translations is t
              and t.dtype == np.dtype(dtype) and np.array_equal(t[2], row)
              and np.array_equal(read_as_stored(path, geometry=False).definition.neutral_translations[2],
                                 want * np.float32([1, -1, 1])), f"{back}")

    # writing never changes an edited array in memory: not a part of the file, not a write that fails half-way
    for path in (out / "Body_qgroup_kept.dna", Path(args.body)):
        for how in ("descriptor only", "failing"):
            dna = read_dna(path, geometry=False)
            t = dna.definition.neutral_translations.astype(np.int32)
            t[2] = [1, 16777217, -2 ** 31]                       # not a float32, and no positive
            dna.definition.neutral_translations = t
            failed = False
            if how == "descriptor only":
                layer_bytes(dna, "desc")
            else:
                dna.definition.neutral_rotations.flags.writeable = False
                try:
                    dna_bytes(dna)
                except ValueError:
                    failed = True
                dna.definition.neutral_rotations.flags.writeable = True
            check(f"{path.name}: a {how} write leaves an edited int32 array as it was (same array, same values)",
                  dna.definition.neutral_translations is t and t.dtype == np.int32
                  and np.array_equal(t[2], [1, 16777217, -2 ** 31])
                  and (failed or how != "failing" or not dna.mirrored))

    # an edited array that can't be made float32 fails the write before any other array is replaced
    dna = read_dna(args.body, geometry=False)
    t = dna.definition.neutral_translations.astype(np.int64)
    t[2] = [1, 2 ** 53 + 1, 3]
    r = dna.definition.neutral_rotations.astype(object)
    r[0, 0] = 10 ** 400                                         # too large for a float
    dna.definition.neutral_translations, dna.definition.neutral_rotations = t, r
    dna.rotation_signs = (-1, 1, 1)                             # something to convert
    try:
        layer_bytes(dna, "desc")
        failed = False
    except (OverflowError, TypeError, ValueError):
        failed = True
    check("a write that fails converting one edited array leaves every other edited array as it was",
          failed and dna.definition.neutral_translations is t and dna.definition.neutral_rotations is r
          and t[2, 1] == 2 ** 53 + 1)

    # an edited integer is written as the float32 the writer would have made of it, right- or left-handed
    big = 2 ** 56 + 2 ** 32 + 1                                 # float64 first would round it otherwise
    for path in (Path(args.body), out / "Body_qgroup_kept.dna"):
        dna = read_dna(path, geometry=False)
        t = dna.definition.neutral_translations.astype(np.int64)
        t[2] = [big, big, big]
        dna.definition.neutral_translations = t
        stored = read_as_stored(write_dna(dna, out / "Body_int.dna"), geometry=False).definition.neutral_translations[2]
        want = np.int64([big] * 3).astype(np.float32) * np.float32([1, -1 if dna.mirrored else 1, 1])   # 0x5b800001
        check(f"{path.name}: an edited integer is written as its float32", np.array_equal(stored, want),
              f"{stored.view(np.uint32)} {want.view(np.uint32)}")

    # an edit that makes a left-handed DNA something the reader refuses is refused before anything is written
    left = read_dna(out / f"{Path(args.face).stem}_kept.dna", geometry=False)
    maps = left.behavior.animated_maps
    maps.input_indices = maps.input_indices.copy()
    maps.input_indices[0] = next(i for i, n in enumerate(left.definition.raw_control_names) if n.endswith(".qx"))
    trans = left.definition.neutral_translations.copy()
    try:
        write_dna(left, out / "Face_refused.dna")
        msg = ""
    except DNAError as exc:
        msg = str(exc)
    check("an edit that makes an animated map read a joint quaternion: the write is refused, nothing written",
          "animated maps" in msg and not (out / "Face_refused.dna").exists()
          and np.array_equal(left.definition.neutral_translations, trans), msg)

    # a file whose correctives read a joint quaternion can't be mirrored by signs: refused with a reason
    face = read_dna(args.face)
    names = face.definition.raw_control_names
    q = next(i for i, n in enumerate(names) if n.endswith(".qx"))
    face.behavior.psd_columns = face.behavior.psd_columns.copy()
    face.behavior.psd_columns[0] = q
    bad = make_left(face, out / "Face_psd_quat.dna", True)
    try:
        read_dna(bad, geometry=False)
        msg = ""
    except DNAError as exc:
        msg = str(exc)
    check("a left-handed file whose correctives read a joint quaternion is refused", "PSD" in msg, msg)

    # a control merely named like a quaternion component (no joint with all four) is an ordinary control
    face = read_dna(args.face)
    names = face.definition.raw_control_names
    q = next(i for i, n in enumerate(names) if n.rpartition(".")[2] not in ("qx", "qy", "qz", "qw"))
    names[q] = "CTRL_scalar.qx"
    face.behavior.psd_columns = face.behavior.psd_columns.copy()
    face.behavior.psd_columns[0] = q
    right = write_dna(face, out / "Face_scalar_qx_right.dna")
    path = make_left(face, out / "Face_scalar_qx.dna", True)
    try:
        diff = differences(read_dna(path), read_dna(right), tol=1e-4)
        ok, msg = not diff, ", ".join(diff[:5])
    except DNAError as exc:
        ok, msg = False, str(exc)
    check("a control only named '….qx' is not a joint quaternion: the file reads", ok, msg)

    # DNA 2.7+ files say which rotation order they use: only XYZ is read
    face = read_dna(args.face, geometry=False)
    face.layer_order.append(("dsce", 1 << 16))
    face.raw_layers["dsce"] = struct.pack(">I3iB", 1, 1, 1, 1, 0)
    try:
        read_dna(write_dna(face, out / "Face_dsce_order.dna"), geometry=False)
        msg = ""
    except DNAError as exc:
        msg = str(exc)
    check("a file whose rotations use another order (XZY) is refused", "order" in msg, msg)

    # the winding vote reads whole polygons
    pts = np.float32([[0, 0, 0], [1, 0, 0], [2, 0, 0], [2, 1, 0], [0, 1, 0]])   # first three corners in a line
    poly = Mesh(pts, np.zeros((5, 2), np.float32), np.float32([[0, 0, -1]]), np.arange(5, dtype=np.uint32),
                np.arange(5, dtype=np.uint32), np.zeros(5, np.uint32), [np.arange(5, dtype=np.uint32)], 0, [], [], [])
    check("a polygon whose first corners are in line: its whole area decides the vote",
          handedness._winding_vote(poly) is True)
    # an older file with a mesh without normals: that mesh keeps its corner order, whatever else is read
    face = read_dna(args.face)
    k = next(i for i, m in enumerate(face.meshes) if m is not None)
    face.meshes[k].normals = np.zeros((0, 3), np.float32)
    face.meshes[k].layout_normals = np.zeros_like(face.meshes[k].layout_normals)
    path = make_left(face, out / "Face_no_normals.dna", False)
    full, part = read_dna(path), read_dna(path, meshes={k})
    raw = read_as_stored(path, meshes={k})
    check("a mesh without normals keeps its corner order, in a full read and in a partial one",
          not full.meshes[k].faces_reversed and not part.meshes[k].faces_reversed
          and all(np.array_equal(a, b) for a, b in zip(full.meshes[k].faces, raw.meshes[k].faces))
          and all(np.array_equal(a, b) for a, b in zip(part.meshes[k].faces, raw.meshes[k].faces)))

    # DNA 2.7+ files declare their face winding: it decides, in either handedness, and writes back as it was
    for tag, src_path, winding, expect in (
            ("right-handed, declared clockwise", Path(args.face), 1, True),
            ("right-handed, declared counter-clockwise", Path(args.face), 0, False),
            ("left-handed, declared clockwise (Unreal's)", out / f"{Path(args.face).stem}_kept.dna", 1, False),
            ("left-handed, declared counter-clockwise", out / f"{Path(args.face).stem}_kept.dna", 0, True)):
        face = read_as_stored(src_path)
        face.layer_order.append(("dsce", 1 << 16))
        face.raw_layers["dsce"] = struct.pack(">I3iB", 0, 1, 1, 1, winding)
        raw_faces = face.meshes[0].faces                     # as the file holds them (no 'dsce' when read)
        path = write_dna(face, out / "Face_winding.dna")
        got = read_dna(path, meshes={0})
        turned = all(np.array_equal(a, b[::-1]) for a, b in zip(got.meshes[0].faces, raw_faces))
        check(f"{tag}: faces {'reversed' if expect else 'kept'}, and written back byte-identical",
              got.meshes[0].faces_reversed == expect and turned == expect and dna_bytes(got) == path.read_bytes())

    # upgrading a newer file keeps its version
    face = read_dna(args.face, geometry=False)
    face.version = (2, 8)
    check("Upgrade DNA keeps a newer file's version", struct.unpack(">HH", dna_bytes(face, upgrade=True)[3:7]) == (2, 8))

    for lp, rp in args.pair:
        left, right = read_dna(lp), read_dna(rp)
        diff = pair_differences(left, right, tol=1e-3)
        check(f"{Path(lp).name} reads as {Path(rp).name}", left.mirrored and not diff, ", ".join(diff[:8]))
        check(f"{Path(lp).name}: written back byte-identical", dna_bytes(left) == Path(lp).read_bytes())
        # the comparison sees a UV moved to another corner
        k = next(i for i, m in enumerate(left.meshes) if m is not None)
        lu = left.meshes[k].layout_uvs
        lu[[0, 1]] = lu[[1, 0]] if lu[0] != lu[1] else lu[[0, 2]]
        check(f"{Path(lp).name}: a UV moved to another corner is seen",
              f"('mesh', {k}, 'layout_uvs')" in pair_differences(left, right, tol=1e-3))
finally:
    tmp.cleanup()
print(f"RESULT {sum(results)}/{len(results)} passed")
