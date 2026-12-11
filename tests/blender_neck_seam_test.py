"""Headless test: a head neutral edit leaves what the head shares with the body where the body has it.

blender -b --factory-startup --python tests/blender_neck_seam_test.py -- <head.dna> <body.dna> <out_dir>

A MetaHuman head DNA has 27 of the body's joints (spine_04 to head, clavicles, upper arms and their correctives),
and its meshes meet the body's at the neck seam, vertex on vertex. Each character below gets the same edit, every
head vertex 1 cm up and 3 % wider, then Apply Neutral:
- A (one skeleton, Keep Neck Seam on): every head LOD's seam vertices stay on the body's, in the DNA and in
  Blender; the edit is whole away from the seam; the shared joints don't move, the face's do. A failure before the
  working copy is written gives the head, DNA and bones back.
- B (Keep Neck Seam off): the seam moves with the edit and a warning says so; the shared joints still don't move,
  nor with Run Joints Matching. Apply Neutral again with the option on, nothing sculpted, puts the seam back.
- C (head alone): its joints not named FACIAL_ don't move; nothing about a seam.
- D (split skeletons): as A, with the body DNA found through the head bones that follow the body's.
- E (bodies assembled without their body rig, one skeleton and split): the seam is still kept.
- F: a seam that can't be found refuses Apply Neutral with Keep Neck Seam on, and applies with a warning with it off.
The seam the checks expect is worked out here on its own: each head LOD's open boundary (edges of one face), paired
vertex by vertex with the body LOD's boundary loop of the same size. Seam and joints are read back from the working
copy written to disk.

Apply Neutral never moves a joint the head shares with the body, even where the two files don't put it at the same
place: the checks are that those joints don't move. A head and body exported together by MetaHuman Creator line up;
the archetype's SKM_Face.dna and SKM_Body.dna (UE 5.7 to 5.9) don't (17 of the 27 shared joints off by up to
3.54 cm). An [INFO] line says when the files don't line up.
"""
import sys
import traceback
from pathlib import Path

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _testutil import reset_scene  # noqa: E402
import mfb  # noqa: E402
from mfb.blender import expression_ui as XU, pose_ui  # noqa: E402
from mfb.blender.assemble import AssembleOptions, assemble  # noqa: E402
from mfb.core import expression as X  # noqa: E402
from mfb.core.skeleton import local_matrices, world_matrices  # noqa: E402
from mfb.core.space import Space  # noqa: E402
from mfb.dna.reader import read_dna  # noqa: E402

head_path, body_path, out = sys.argv[sys.argv.index("--") + 1:][:3]
Path(out).mkdir(parents=True, exist_ok=True)
out = Path(__import__("tempfile").mkdtemp(dir=out, prefix="run_"))
reset_scene()
bpy.ops.wm.save_as_mainfile(filepath=str(out / "neck_seam_test.blend"))
mfb.register()
ctx = bpy.context
st = ctx.scene.mfb_expr
results = []
TOL_CM = 1e-4


def check(label, cond, detail=""):
    results.append(bool(cond))
    print(f"[{'PASS' if cond else 'FAIL'}] {label}{' - ' + detail if detail else ''}")


def run(op, **kw):
    try:
        done = op(**kw)
    except RuntimeError as exc:
        return str(exc)
    return None if done == {"FINISHED"} else f"returned {done}"


def joint_world(dna):
    """{joint name: world rest position, in metres, Blender axes}"""
    d = dna.definition
    w = world_matrices(local_matrices(d.neutral_translations, d.neutral_rotations,
                                      degrees=dna.descriptor.rotation_unit == "degrees"), d.joint_parents)
    return dict(zip(d.joint_names, Space.for_dna(dna).points(w[:, :3, 3])))


def bone_heads(arm):
    return {b.name: np.array(b.head_local) for b in arm.data.bones}


def edit_head(arm):
    """Every point of the head's Basis 1 cm up and 3 % wider (about the head's centre)."""
    head = XU._head_mesh(arm)
    co = XU._basis_coords(head).astype(np.float64)
    c = co.mean(0)
    up = 0.01 if arm.get("mfb_metres", True) else 1.0
    new = co.copy()
    new[:, :2] = c[:2] + (co[:, :2] - c[:2]) * 1.03
    new[:, 2] += up
    XU._set_basis(head, new)
    return co, new


def open_boundary(mesh):
    """Position indexes on the edges only one face of `mesh` (a DNA mesh) uses."""
    count = {}
    for f in mesh.faces:
        p = [int(mesh.layout_positions[i]) for i in f]
        for u, v in zip(p, p[1:] + p[:1]):
            if u != v:
                e = (min(u, v), max(u, v))
                count[e] = count.get(e, 0) + 1
    return sorted({v for e, n in count.items() if n == 1 for v in e})


def expected_seam(src_head, src_body):
    """{head mesh name: (body mesh index, head vertices, their body vertices)}: each head LOD's whole open boundary,
    paired with the body LOD whose open boundary has as many vertices, nearest vertex to nearest vertex."""
    hs, bs = Space.for_dna(src_head), Space.for_dna(src_body)
    rims = {b: open_boundary(m) for b, m in enumerate(src_body.meshes)
            if src_body.definition.mesh_names[b].startswith("body_lod")}
    res = {}
    for k, n in enumerate(src_head.definition.mesh_names):
        if not n.startswith("head_lod"):
            continue
        h = open_boundary(src_head.meshes[k])
        b = next(b for b, r in rims.items() if len(r) == len(h))
        hp, bp = hs.points(src_head.meshes[k].positions[h]), bs.points(src_body.meshes[b].positions[rims[b]])
        near = np.linalg.norm(hp[:, None] - bp[None], axis=2).argmin(1)
        res[n] = (b, np.array(h), np.array(rims[b])[near])
    return res


def saved(arm):
    """The head DNA of `arm` as written to disk."""
    return read_dna(arm["mfb_head_dna"], blend_shapes=False)


class Op:
    """Stands in for an operator, to read what Apply Neutral reports."""
    def __init__(self):
        self.reports = []

    def report(self, kind, text):
        self.reports.append((set(kind), text))


def seam_off_cm(arm, seam, head=None):
    """{head mesh name: largest distance (cm) from a seam vertex of the head DNA (`head`, else the working copy on
    disk) to its body vertex in the body's DNA}"""
    head = head or saved(arm)
    body = XU._body_dna(arm)
    hs, bs = Space.for_dna(head), Space.for_dna(body)
    return {n: float(np.linalg.norm(hs.points(head.meshes[head.definition.mesh_names.index(n)].positions[h])
                                    - bs.points(body.meshes[b].positions[v]), axis=1).max()) * 100
            for n, (b, h, v) in seam.items()}


def world_points(obj):
    co = XU._basis_coords(obj).astype(np.float64)
    m = np.array(obj.matrix_world)
    return co @ m[:3, :3].T + m[:3, 3]


try:
    src_head = read_dna(head_path, blend_shapes=False)
    src_body = read_dna(body_path, blend_shapes=False)
    shared = set(src_head.definition.joint_names) & set(src_body.definition.joint_names)
    seam = expected_seam(src_head, src_body)
    sizes = {n: len(h) for n, (_, h, _) in seam.items()}
    check("the source files: every head LOD has an open neck boundary, with a body LOD's as large",
          len(seam) == sum(n.startswith("head_lod") for n in src_head.definition.mesh_names)
          and all(sizes.values()), str(sizes))
    hj, bj = joint_world(src_head), joint_world(src_body)
    check("the source files: head and body share joints", len(shared) > 0, f"{len(shared)} shared")
    off = {n: float(np.linalg.norm(hj[n] - bj[n])) * 100 for n in shared if not np.allclose(hj[n], bj[n], atol=1e-6)}
    if off:                                         # the archetype's files; Apply Neutral leaves them as they are
        worst = max(off, key=off.get)
        print(f"[INFO] the source files don't line up: {len(off)} of the {len(shared)} joints the head shares with "
              f"the body aren't at the body's place (up to {off[worst]:.2f} cm, {worst}); the checks below only "
              f"check that they don't move")

    def character(name, **kw):
        res = assemble(AssembleOptions(head_dna=head_path, body_dna=body_path if kw.pop("body", True) else "",
                                       name=name, materials=False, lods={0, 1}, **kw))
        return res["armatures"]["head"]

    # ------------------------------------------------------------------ A: one skeleton, Keep Neck Seam on
    a = character("A")
    st.armature = a
    bpy.ops.mfb.expr_refresh()
    st.mode = "NEUTRAL"
    st.match_joints = st.transfer_lods = st.keep_neck_seam = True
    found, lost = XU._neck_seam(a, XU._dna(a), XU._space(a, XU._dna(a)),
                                [k for k, n in enumerate(XU._dna(a).definition.mesh_names) if n.startswith("head_lod")])
    names_a = XU._dna(a).definition.mesh_names
    check("A: Keep Neck Seam finds the whole neck boundary of every head LOD",
          lost is None and {names_a[k]: len(i) for k, (i, _) in found.items()} == sizes
          and all(set(found[names_a.index(n)][0]) == set(h) for n, (_, h, _) in seam.items()),
          str({names_a[k]: len(i) for k, (i, _) in found.items()}) + (f" ({lost})" if lost else ""))
    before = seam_off_cm(a, seam, XU._dna(a))
    check("A: the seam is on the body to start with (within 0.05 cm, the lower LODs' own gap)",
          max(before.values()) < 0.05, str({k: round(v, 5) for k, v in before.items()}))
    bones0, joints0 = bone_heads(a), joint_world(XU._dna(a))
    co0, edited = edit_head(a)
    dna0 = XU._dna(a)
    positions0 = dna0.meshes[0].positions.copy()
    real_commit = XU.ex_commit

    def failing_commit(*_a, **_k):
        raise MemoryError("no room")
    XU.ex_commit = failing_commit
    try:
        err = run(bpy.ops.mfb.expr_apply_neutral)
    finally:
        XU.ex_commit = real_commit
    head_a = XU._head_mesh(a)
    check("A: a failure before the working copy is written gives the edited head, the DNA and the bones back",
          err is not None and "no room" in err and np.allclose(XU._basis_coords(head_a), edited, atol=1e-7)
          and np.array_equal(XU._dna(a).meshes[0].positions, positions0)
          and all(np.allclose(bone_heads(a)[n], bones0[n]) for n in bones0), err or "ran")
    err = run(bpy.ops.mfb.expr_apply_neutral)
    check("A: Apply Neutral runs", err is None, err or "")
    after = seam_off_cm(a, seam)
    check("A: every head LOD's whole seam is on the body (the DNA on disk)",
          set(after) == set(seam) and max(after.values()) < TOL_CM, str({k: round(v, 6) for k, v in after.items()}))
    body_objs = {o.data.name.split(".")[0]: o for o in a.children if o.type == "MESH" and o.get("mfb_role") == "body"}
    lod_objs = {o.data.name.split(".")[0]: o for o in a.children if o.type == "MESH"
                and o.data.name.startswith("head_lod")}
    gaps = {}
    # head LOD 0 and 1 are cut to fit body LOD 0 (LOD 2 and 3 to body LOD 1, ...: see expected_seam), whatever LOD
    # collection assembly puts them in
    for name, bname in (("head_lod0_mesh", "body_lod0_mesh"), ("head_lod1_mesh", "body_lod0_mesh")):
        hp, bp = world_points(lod_objs[name]), world_points(body_objs[bname])
        _, idx, vert = seam[name]
        gaps[name] = float(np.linalg.norm(hp[idx] - bp[vert], axis=1).max()) * (100 if a.get("mfb_metres", True) else 1)
    check("A: in Blender too, the LOD 0 and LOD 1 heads meet the body",
          set(gaps) == {"head_lod0_mesh", "head_lod1_mesh"} and max(gaps.values()) < TOL_CM, str(gaps))
    basis = XU._basis_coords(head_a).astype(np.float64)
    far = np.linalg.norm(co0 - co0[np.argmin(co0[:, 2])], axis=1).argmax()     # the point farthest from the neck
    check("A: away from the seam the edit is whole", np.allclose(basis[far], edited[far], atol=1e-6))
    joints1 = joint_world(saved(a))
    moved = {n: float(np.linalg.norm(joints1[n] - joints0[n])) * 100 for n in joints0}
    check("A: the joints the body shares don't move (DNA)", max(moved[n] for n in shared) < 1e-6,
          f"max {max(moved[n] for n in shared):.2e} cm")
    check("A: the face's joints do", max(v for n, v in moved.items() if n not in shared) > 0.1,
          f"max {max(v for n, v in moved.items() if n not in shared):.3f} cm")
    bones1 = bone_heads(a)
    check("A: nor do their bones", all(np.allclose(bones1[n], bones0[n], atol=1e-7) for n in shared if n in bones0))
    check("A: the head DNA's shared joints are still where the source head has them",
          all(np.allclose(joints1[n], hj[n], atol=1e-6) for n in shared),
          f"max {max(float(np.linalg.norm(joints1[n] - hj[n])) for n in shared) * 100:.2e} cm")
    check("A: the status says so", f"neck seam kept ({sizes['head_lod0_mesh']} vertices)" in st.status
          and "shared with the body kept" in st.status, st.status)

    # ------------------------------------------------------------------ B: Keep Neck Seam off, then on again
    b = character("B")
    st.armature = b
    bpy.ops.mfb.expr_refresh()
    st.keep_neck_seam = False
    joints0 = joint_world(XU._dna(b))
    edit_head(b)
    op = Op()
    done = XU._apply_neutral(op, ctx)
    off = seam_off_cm(b, seam)
    warned = [r for k, r in op.reports if "WARNING" in k]
    check("B: with Keep Neck Seam off, the seam moves with the edit, and a warning says how far", done == {"FINISHED"}
          and off["head_lod0_mesh"] > 0.5 and warned and f"{max(off.values()):.3f} cm" in warned[0],
          f"{off['head_lod0_mesh']:.3f} cm; {warned}")
    joints1 = joint_world(XU._dna(b))
    check("B: the shared joints still don't move",
          max(float(np.linalg.norm(joints1[n] - joints0[n])) for n in shared) < 1e-8)
    st.mode = "JOINTS"
    err = run(bpy.ops.mfb.expr_match_joints)
    joints2 = joint_world(XU._dna(b))
    check("B: nor with Run Joints Matching", err is None
          and max(float(np.linalg.norm(joints2[n] - joints0[n])) for n in shared) < 1e-8, err or st.status)
    st.mode = "NEUTRAL"
    st.keep_neck_seam = True
    err = run(bpy.ops.mfb.expr_apply_neutral)
    back = seam_off_cm(b, seam)
    check("B: Apply Neutral again with Keep Neck Seam on, nothing sculpted since, puts the seam back on the body",
          err is None and max(back.values()) < TOL_CM, (err or "") + str({k: round(v, 6) for k, v in back.items()}))
    moved = float(st.status.split("neutral moved up to ")[1].split(" cm")[0]) if "moved up to" in st.status else 0
    check("B: and its status gives how far that moved the neutral", abs(moved - off["head_lod0_mesh"]) < 0.01,
          st.status)

    # ------------------------------------------------------------------ G: a Basis edit the seam takes back whole
    g = character("G")
    st.armature = g
    bpy.ops.mfb.expr_refresh()
    st.keep_neck_seam = True
    head = XU._head_mesh(g)
    _, rim, _ = seam["head_lod0_mesh"]
    src = None

    def seam_only(how):
        """Move the head's seam 1 cm up, fading out as Keep Neck Seam fades its hold (so that it takes the edit back
        whole), by `how`, and apply."""
        global src
        co = XU._basis_coords(head).astype(np.float64)
        space = XU._space(g, XU._dna(g))
        dco = XU._to_dna(space, co)
        up = XU._to_dna(space, co + [0, 0, 0.01 if g.get("mfb_metres", True) else 1.0]) - dco
        co = XU._to_blender(space, X.hold_seam(dco, dco, rim, dco[rim] + up[rim], XU._seam_radius(XU._dna(g))))
        if how == "Apply Neutral":
            XU._set_basis(head, co)
            return run(bpy.ops.mfb.expr_apply_neutral)
        if src is None:
            src = bpy.data.objects.new("G_scan", bpy.data.meshes.new("G_scan"))
            src.data.from_pydata(co.tolist(), [], [])
            ctx.scene.collection.objects.link(src)
            src.matrix_world = head.matrix_world
        src.data.vertices.foreach_set("co", co.astype(np.float32).ravel())
        src.data.update()
        st.source_mesh = src
        return run(bpy.ops.mfb.expr_neutral_from_mesh)
    err = seam_only("Apply Neutral")            # the first puts the seam exactly where the body has it
    on_body = XU._basis_coords(head).astype(np.float64)
    for how in ("Apply Neutral", "Neutral From Mesh"):
        positions0 = XU._dna(g).meshes[0].positions.copy()
        err = err or seam_only(how)
        check(f"G ({how}): an edit only of the seam changes nothing in the DNA, and puts the head's neck back on the "
              f"body", err is None and np.array_equal(XU._dna(g).meshes[0].positions, positions0)
              and np.allclose(XU._basis_coords(head), on_body, atol=1e-6), (err or "") + " " + st.status)

    # ------------------------------------------------------------------ C: a head alone
    c = character("C", body=False)
    st.armature = c
    bpy.ops.mfb.expr_refresh()
    face = XU._shared_joints(c, XU._dna(c))
    names = XU._dna(c).definition.joint_names
    check("C: a head alone keeps its joints not named FACIAL_ (the body's in a MetaHuman)",
          {n for n, f in zip(names, face) if f} == shared, f"{int(face.sum())} kept")
    joints0 = joint_world(XU._dna(c))
    edit_head(c)
    err = run(bpy.ops.mfb.expr_apply_neutral)
    joints1 = joint_world(XU._dna(c))
    check("C: Apply Neutral moves none of them, and says nothing of a seam", err is None
          and max(float(np.linalg.norm(joints1[n] - joints0[n])) for n in shared) < 1e-8
          and "neck seam" not in st.status, st.status)

    # ------------------------------------------------------------------ D: split skeletons
    d = character("D", combine_skeletons=False)
    st.armature = d
    bpy.ops.mfb.expr_refresh()
    check("D: the head armature finds the body DNA through the bones that follow the body's",
          XU._body_dna(d) is not None)
    edit_head(d)
    err = run(bpy.ops.mfb.expr_apply_neutral)
    split = seam_off_cm(d, seam)
    check("D: the seam stays on the body", err is None and max(split.values()) < TOL_CM,
          err or str({k: round(v, 6) for k, v in split.items()}))

    # ------------------------------------------------------------------ E: bodies assembled without their rig
    for label, kw in (("one skeleton", {}), ("split skeletons", {"combine_skeletons": False})):
        e = character("E" + label[0], body_rig=False, **kw)
        st.armature = e
        bpy.ops.mfb.expr_refresh()
        edit_head(e)
        err = run(bpy.ops.mfb.expr_apply_neutral)
        kept = seam_off_cm(e, seam) if XU._body_owner(e) is not None else {}
        check(f"E: with a body assembled without its rig ({label}), the seam is kept", err is None and kept
              and max(kept.values()) < TOL_CM, err or str({k: round(v, 6) for k, v in kept.items()}))

    # ------------------------------------------------------------------ F: a seam that can't be found
    f = character("F")
    st.armature = f
    bpy.ops.mfb.expr_refresh()
    real_seam = XU._neck_seam
    XU._neck_seam = lambda *_a, **_k: ({}, "the body's body_lod0_mesh no longer has the vertex count it was "
                                           "assembled with")
    try:
        edit_head(f)
        st.keep_neck_seam = True
        positions0 = XU._dna(f).meshes[0].positions.copy()
        err = run(bpy.ops.mfb.expr_apply_neutral)
        check("F: with Keep Neck Seam on, Apply Neutral refuses and says why", err is not None
              and "Keep Neck Seam" in err and np.array_equal(XU._dna(f).meshes[0].positions, positions0), err or "ran")
        st.keep_neck_seam = False
        op = Op()
        done = XU._apply_neutral(op, ctx)
        check("F: with it off, the edit is applied, with a warning that the seam wasn't checked",
              done == {"FINISHED"} and not np.array_equal(XU._dna(f).meshes[0].positions, positions0)
              and any("wasn't checked" in r for _, r in op.reports), str(op.reports))
    finally:
        XU._neck_seam = real_seam
        st.keep_neck_seam = True

    # ------------------------------------------------------------------ H: the body's DNA file is gone
    h = character("H")
    st.armature = h
    bpy.ops.mfb.expr_refresh()
    gone = str(out / "gone_body.dna")
    real_body = h[XU.rig.PROP_BODY_DNA]
    h[XU.rig.PROP_BODY_DNA] = gone                       # a body rig's working DNA that isn't there any more
    pose_ui.forget_dna(h, "body")
    try:
        edit_head(h)
        st.keep_neck_seam = True
        positions0 = XU._dna(h).meshes[0].positions.copy()
        err = run(bpy.ops.mfb.expr_apply_neutral)
        check("H: with the body's DNA file gone and Keep Neck Seam on, Apply Neutral refuses and names it",
              err is not None and "gone_body.dna" in err
              and np.array_equal(XU._dna(h).meshes[0].positions, positions0), err or "ran")
        st.keep_neck_seam = False
        op = Op()
        done = XU._apply_neutral(op, ctx)
        joints = XU._shared_joints(h, XU._dna(h))
        check("H: with it off, the head edit applies with a warning, and Match Joints still keeps the 27 joints",
              done == {"FINISHED"} and not np.array_equal(XU._dna(h).meshes[0].positions, positions0)
              and any("wasn't checked" in r and "gone_body.dna" in r for _, r in op.reports)
              and {n for n, f in zip(XU._dna(h).definition.joint_names, joints) if f} == shared, str(op.reports))
    finally:
        h[XU.rig.PROP_BODY_DNA] = real_body
        pose_ui.forget_dna(h, "body")
        st.keep_neck_seam = True

    # ------------------------------------------------------------------ the core pairing on its own
    sq = np.array([[0.0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]])
    big = np.vstack([sq, sq + [3.0, 0, 0]])
    got = X.neck_seam(sq, [np.arange(4)], [(big, [np.arange(8)]), (sq.copy(), [np.arange(4)])], 1e-3)
    check("neck_seam: of two body meshes the head's loop meets, the one whose loop it covers whole",
          got[1] == 1 and list(got[2]) == [0, 1, 2, 3], str(got))
    crowd = np.array([[0.9, 0.9, 0.9], [0.1, 0.1, 0.1]])
    got = X.neck_seam(crowd[::-1].copy(), [np.array([0, 1])], [(crowd, [np.array([0, 1])])], 0.5)
    check("neck_seam: an exact match next to a farther candidate is found", list(got[2]) == [1, 0], str(got))
    try:
        X.neck_seam(sq, [np.arange(4)], [(sq[:3].copy(), [np.arange(3)])], 1e-3)
        check("neck_seam: a loop only partly on the body is refused", False)
    except ValueError as exc:
        check("neck_seam: a loop only partly on the body is refused", "off the body" in str(exc), str(exc))
    try:
        X.neck_seam(sq, [np.arange(4)], [(big, [np.arange(8)])], 1e-3)
        check("neck_seam: a head loop covering only part of the body's loop is refused", False)
    except ValueError as exc:
        check("neck_seam: a head loop covering only part of the body's loop is refused", "only part" in str(exc),
              str(exc))
    try:
        X.neck_seam(sq, [np.arange(4)], [(big, [np.arange(4, 8)])], 1e-3)
        check("neck_seam: a body that covers the head's boundary with its own surface (a combined mesh) is refused",
              False)
    except ValueError as exc:
        check("neck_seam: a body that covers the head's boundary with its own surface (a combined mesh) is refused",
              "no open boundary" in str(exc), str(exc))
    quad = [np.array([0, 1, 2, 3])]
    check("boundary_loops: a lone quad is one loop of 4, two joined quads one of 6",
          [len(v) for v in X.boundary_loops(quad, np.arange(4))] == [4]
          and [len(v) for v in X.boundary_loops([np.array([0, 1, 4, 5]), np.array([1, 2, 3, 4])], np.arange(6))]
          == [6])

    # ------------------------------------------------------------------ hold_seam on its own
    rest = np.array([[0.0, 0, 0], [1.0, 0, 0], [3.0, 0, 0]])
    new = rest + [0, 0, 1.0]
    held = X.hold_seam(rest, new, np.array([0]), np.array([[0.0, 0, 0]]), 2.0)
    check("hold_seam: the seam on its target, half way eased half, nothing from the radius on",
          np.allclose(held[0], [0, 0, 0]) and np.isclose(held[1, 2], 0.5) and np.allclose(held[2], new[2]),
          str(held.tolist()))
except Exception as exc:
    traceback.print_exc()
    check("the suite ran to the end", False, f"{type(exc).__name__}: {exc}")
finally:
    __import__("shutil").rmtree(out, ignore_errors=True)

print(f"\n{sum(results)}/{len(results)} checks passed")
