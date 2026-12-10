"""Headless test: a character from left-handed DNA files assembles, rigs and exports like the right-handed
original (#32).
blender -b --factory-startup --python tests/blender_handedness_test.py -- <ArchetypeDNA folder> <out>
    [<left-handed SKM_Face.dna> <left-handed SKM_Body.dna>]...

Left-handed copies of the archetype's files, ('left', 'up', 'front') -> ('left', 'down', 'front'), are built by
tests/_left_handed.py, independently of the add-on's conversion. Each optional pair of files is the same archetype
exported by Unreal (with the MetaHuman-compatible axes, Left, Down, Front, or with its Default axes, Left, Front,
Up; Epic's data, never in the repository): Unreal's own left-handed files are checked the same way, in Blender's
space, so their axes may differ from the archetype's. Each left-handed character must hold the same bones,
vertices and face directions as the original, pose the same way through the face board, RBF and twist/swing rigs,
and the export must write its files back unchanged.
"""
import math
import sys
import tempfile
import traceback
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Quaternion

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _testutil import reset_scene  # noqa: E402
import mfb  # noqa: E402
from mfb.blender import rig  # noqa: E402
from mfb.blender.assemble import AssembleOptions, assemble  # noqa: E402
from mfb.dna.reader import read_dna  # noqa: E402
from _left_handed import make_left, matrix_to_euler_xyz  # noqa: E402
from mfb.core.skeleton import euler_to_matrix  # noqa: E402
from mfb.dna.reader import DIRECTIONS  # noqa: E402
from mfb.dna.writer import write_dna  # noqa: E402


def other_axes(src, dst) -> Path:
    """The right-handed archetype head in other right-handed axes (left, back, up), the same character: its root
    joints turned and its geometry re-expressed, every joint keeping its own local axes."""
    dna = read_dna(src)
    P = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], np.float64)   # (left, up, front) -> (left, back, up)
    dna.descriptor.axis_ids = tuple(DIRECTIONS.index(a) for a in ("left", "back", "up"))
    d = dna.definition
    roots = np.flatnonzero(np.asarray(d.joint_parents) == np.arange(len(d.joint_parents)))
    t, r = d.neutral_translations.astype(np.float64), d.neutral_rotations.astype(np.float64)
    t[roots] = t[roots] @ P.T
    r[roots] = matrix_to_euler_xyz(P @ euler_to_matrix(r[roots]))
    d.neutral_translations, d.neutral_rotations = t.astype(np.float32), r.astype(np.float32)
    for m in dna.meshes:
        if m is not None:
            m.positions, m.normals = (m.positions @ P.T).astype(np.float32), (m.normals @ P.T).astype(np.float32)
            for b in m.blend_shapes:
                b.deltas = (b.deltas @ P.T).astype(np.float32)
    return write_dna(dna, dst)

argv = sys.argv[sys.argv.index("--") + 1:]
folder, out = Path(argv[0]), Path(argv[1])
unreal = [(Path(argv[i]), Path(argv[i + 1])) for i in range(2, len(argv) - 1, 2)]
out.mkdir(parents=True, exist_ok=True)
reset_scene()
mfb.register()
results = []


def check(label, cond, detail=""):
    results.append(bool(cond)); print(f"[{'PASS' if cond else 'FAIL'}] {label}{' - ' + detail if detail else ''}")


def build(head, body):
    reset_scene()
    res = assemble(AssembleOptions(head_dna=str(head), body_dna=str(body), name="C", materials=False))
    return res["armatures"]["head"]


def weights(arm) -> dict:
    """Each RBF solver's pose weights from the last rig update, by rig and solver."""
    out = {}
    for kind in ("head", "body"):
        try:
            rt = rig.runtime(arm, kind)
        except Exception:
            continue
        rbf = getattr(rt.rig, "rbf", None)
        for i, w in (getattr(rbf, "last_weights", None) or {}).items():
            out[f"{kind} {i}"] = np.array(w, np.float64)
    return out


def state(arm):
    """Bones (armature space, rest and posed), mesh vertices (world, evaluated), face normals and RBF weights."""
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    rest = {b.name: np.array(b.matrix_local) for b in arm.data.bones}
    posed = {p.name: np.array(p.matrix) for p in arm.pose.bones}
    verts, normals = {}, {}
    for o in arm.children:
        if o.type != "MESH":
            continue
        key = o.data.name.split(".")[0]
        ev = o.evaluated_get(deps)
        me = ev.to_mesh()
        co = np.zeros(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        verts[key] = co.reshape(-1, 3) @ np.array(o.matrix_world)[:3, :3].T + np.array(o.matrix_world)[:3, 3]
        nrm = np.zeros(len(me.polygons) * 3)
        me.polygons.foreach_get("normal", nrm)
        normals[key] = nrm.reshape(-1, 3)
        ev.to_mesh_clear()
    return rest, posed, verts, normals, weights(arm)


DRIVERS = (("spine_04", (0, 1, 0), 20), ("head", (1, 0, 0), 35), ("upperarm_l", (0, 0, 1), 70),
           ("hand_l", (1, 0, 0), 60))


def pose(arm, ref=None, frames=None):
    """Jaw open on the face board, the head turned (neck RBF correctives of the head DNA, on joints the body DNA
    also has), an arm raised (body RBF correctives) and a hand turned (twist). With `ref` (the posed
    bones of the original) the driver bones take the same rotations in armature space, whatever their own axes."""
    board = bpy.data.objects[arm[rig.PROP_BOARD_NAME]]
    board.pose.bones["CTRL_C_jaw"].location.y = board["mfb_board_unit"]
    for name, axis, deg in DRIVERS:                      # parents first
        pb = arm.pose.bones[name]
        pb.rotation_mode = "QUATERNION"
        if ref is None:
            pb.rotation_quaternion = Quaternion(axis, math.radians(deg))
        else:
            pb.matrix = Matrix((ref[name] @ frames[name]).tolist())
            bpy.context.view_layer.update()
    rig.update_rig(arm, force=True)


def bone_frames(rest, other) -> tuple[dict, str]:
    """Per bone, the change of local axes from the original's bones to another character's (identity when their
    DNA files use the same axes): a rotation that only permutes and signs the axes, or a reason it isn't one."""
    frames = {}
    for name, a in rest[0].items():
        p = np.eye(4)
        p[:3, :3] = a[:3, :3].T @ other[0][name][:3, :3]
        q = np.round(p[:3, :3])
        if np.abs(p[:3, :3] - q).max() > 1e-3 or not np.array_equal(np.abs(q).sum(0), [1, 1, 1]) \
                or round(np.linalg.det(q)) != 1:
            return {}, f"{name}: its axes aren't the original's, permuted"
        p[:3, :3] = q
        frames[name] = p
    return frames, f"{len({tuple(f.ravel()) for f in frames.values()})} sets of axes"


def aligned(state_, frames):
    """A state with its bones' axes brought back to the original's."""
    bones = [{k: v @ frames[k].T for k, v in part.items()} for part in state_[:2]]
    return (*bones, *state_[2:])


def compare(a, b) -> tuple[float, str]:
    """The largest difference between two states (inf if they can't be compared), and where."""
    worst, where = 0.0, ""
    for i, (x, y) in enumerate(zip(a, b)):
        if x.keys() != y.keys():
            return math.inf, f"part {i}: names differ"
        for k in x:
            if x[k].shape != y[k].shape:
                return math.inf, f"{k}: shapes {x[k].shape} {y[k].shape}"
            if not (np.isfinite(x[k]).all() and np.isfinite(y[k]).all()):
                return math.inf, f"{k}: not a finite number"
            if len(x[k]):
                d = float(np.abs(x[k] - y[k]).max())
                if d > worst:
                    worst, where = d, k
    return worst, where


PARTS = ("rest bones", "posed bones", "vertices", "face normals", "RBF weights")


def same(label, a, b, tol):
    """`tol`: the largest difference allowed in each part (PARTS)."""
    found = [compare((x,), (y,)) for x, y in zip(a, b)]
    check(label, all(d < t for (d, _), t in zip(found, tol)),
          ", ".join(f"{n} {d:.1e}{' at ' + w if d >= t else ''}" for n, (d, w), t in zip(PARTS, found, tol)))


def rigs_move(arm, rest, posed):
    """The posed state moves what the comparison relies on: the jaw, an RBF solver's weights, and the forearm twist
    joints by their own (local) rotation, which only the twist / swing rig gives them."""
    jaw = float(np.abs(posed[1]["FACIAL_C_Jaw"] - rest[1]["FACIAL_C_Jaw"]).max())
    rbf = min(max((float(np.abs(posed[4][k] - rest[4][k]).max()) for k in posed[4] if k in rest[4]
                   and k.startswith(kind)), default=0.0) for kind in ("head", "body"))
    twist = [math.degrees(arm.pose.bones[n].matrix_basis.to_quaternion().angle)
             for n in ("lowerarm_twist_01_l", "lowerarm_twist_02_l")]
    return jaw, rbf, twist


tmp = tempfile.TemporaryDirectory(prefix="handed_", dir=out, ignore_cleanup_errors=True)
work = Path(tmp.name)
try:
    face, body = folder / "SKM_Face.dna", folder / "SKM_Body.dna"
    arm = build(face, body)
    right_rest = state(arm)
    pose(arm)
    right_posed = state(arm)
    jaw, rbf, twist = rigs_move(arm, right_rest, right_posed)
    check("the pose moves the jaw, a neck (head) and a body RBF solver and the twist joints (so comparing posed "
          "states means something)",
          jaw > 1e-3 and rbf > 0.3 and all(t > 0.5 for t in twist),
          f"jaw {jaw:.3f}, RBF weight {rbf:.2f}, forearm twist joints turned {twist[0]:.1f}° and {twist[1]:.1f}°")

    # a head in other axes whose shared joints keep the body's local axes is the same character: accepted
    turned = other_axes(face, work / "Face_other_axes.dna")
    arm = build(turned, body)
    same("a right-handed head in other axes (left, back, up), its joints' own axes kept, assembles on the body as "
         "the same character", right_rest, state(arm), (1e-4, 1e-4, 1e-5, 1e-3, 1e-4))
    pose(arm)
    same("the same, posed", right_posed, state(arm), (1e-4, 1e-4, 1e-5, 1e-3, 1e-4))

    sets = [("built here", make_left(read_dna(face), work / "Face_left.dna", True),
             make_left(read_dna(body), work / "Body_left.dna", True), (1e-5,) * len(PARTS))]
    for n, (uface, ubody) in enumerate(unreal):
        # Unreal recomputes some floats (joint group values move by up to 1e-5 cm, some neutral rotations are
        # written as another Euler triple of the same rotation): bones and vertices stay within float noise, and the
        # normals of the smallest faces by a few thousandths. A mirrored axis or face would differ by about 2.
        sets.append((f"exported by Unreal ({uface.name})", uface, ubody, (1e-3, 1e-3, 1e-5, 1e-2, 1e-3)))
    for tag, lface, lbody, tol in sets:
        arm = build(lface, lbody)
        check(f"{tag}: the left-handed head and body assemble", arm is not None and len(arm.data.bones) > 1000,
              f"{len(arm.data.bones)} bones")
        left_rest = state(arm)
        # a file in other axes (Unreal's Default: left, front, up) gives each bone other local axes, the same bone
        frames, how = bone_frames(right_rest, left_rest)
        check(f"{tag}: every bone has the original's axes, at most permuted", frames, how)
        same(f"{tag}: at rest, the same bones, vertices and face directions as the original", right_rest,
             aligned(left_rest, frames), tol)
        permuted = not all(np.array_equal(f, np.eye(4)) for f in frames.values())
        pose(arm, right_posed[1], frames) if permuted else pose(arm)
        if permuted:
            # In other axes Unreal converts each joint rotation delta as a rotation of its own, while RigLogic adds
            # Euler angles to the neutral ones: blended, the rig moves a little differently from the original, in
            # Unreal as here (tests/dna_handedness_test.py --pair checks that the file is read as Unreal wrote it).
            tol = (3e-2, 3e-2, 1e-3, 3e-2, 3e-3)
        same(f"{tag}: posed (jaw, head turned, arm raised, hand turned), the same bones, vertices, RBF weights"
             + (" (within the drift of Unreal's conversion to other axes)" if permuted else ""),
             right_posed, aligned(state(arm), frames), tol)

        exp = work / f"export_{len(results)}"
        r = bpy.ops.mfb.export_unreal(directory=str(exp), armature=arm.name, character=False, animation=False)
        check(f"{tag}: Export to Unreal writes the left-handed files back byte-identical",
              r == {"FINISHED"} and (exp / "C_head.dna").read_bytes() == lface.read_bytes()
              and (exp / "C_body.dna").read_bytes() == lbody.read_bytes())

        if permuted:
            # the head's and the body's shared neck joints would have different local axes: refused
            try:
                build(lface, body)
                msg = ""
            except ValueError as exc:
                msg = str(exc)
            check(f"{tag}: a head in other axes than its body is refused, naming the files' axes",
                  "joints they share other axes" in msg and "left, front, up" in msg, msg)
            # turned 4 degrees at its root, its neck joints are no longer exactly permuted: still refused
            dna = read_dna(lface)
            d = dna.definition
            roots = np.flatnonzero(np.asarray(d.joint_parents) == np.arange(len(d.joint_parents)))
            r = d.neutral_rotations.copy()
            r[roots, 0] += 4
            d.neutral_rotations = r
            edited = write_dna(dna, work / f"{lface.stem}_turned.dna")
            try:
                build(edited, body)
                msg = ""
            except ValueError as exc:
                msg = str(exc)
            check(f"{tag}: the same head turned 4 degrees at its root is refused too",
                  "joints they share other axes" in msg, msg)
            # a refusal changes nothing in Blender, in a new scene or the current one
            for new_scene in (False, True):
                reset_scene()
                scene = bpy.context.window.scene
                units = (scene.unit_settings.system, scene.unit_settings.scale_length, scene.unit_settings.length_unit)
                before = (len(bpy.data.scenes), len(bpy.data.collections), len(bpy.data.objects))
                try:
                    assemble(AssembleOptions(head_dna=str(lface), body_dna=str(body), name="C", materials=False,
                                             new_scene=new_scene, metres=False))
                    refused = False
                except ValueError:
                    refused = True
                check(f"{tag}: refused {'in a new scene' if new_scene else 'in the current scene'}, nothing changed",
                      refused and bpy.context.window.scene == scene
                      and (len(bpy.data.scenes), len(bpy.data.collections), len(bpy.data.objects)) == before
                      and (scene.unit_settings.system, scene.unit_settings.scale_length,
                           scene.unit_settings.length_unit) == units)
            continue
        arm = build(lface, body)
        same(f"{tag}: a left-handed head on a right-handed body, the same character", right_rest, state(arm), tol)
        pose(arm)
        same(f"{tag}: the same, posed (the head's neck correctives read the shared neck joints)", right_posed,
             state(arm), tol)
        # a lone control named like a quaternion of a shared joint isn't one the rig reads: still accepted
        dna = read_dna(lface)
        names = list(dna.definition.raw_control_names)
        k = next(i for i, n in enumerate(names) if not n.rpartition(".")[2].startswith("q"))
        names[k] = "spine_04_latissimus_r.qx"                  # 19 degrees apart in the archetype's head and body
        dna.definition.raw_control_names = names
        renamed = write_dna(dna, work / f"{lface.stem}_scalar_qx.dna")
        try:
            build(renamed, body)
            msg = ""
        except ValueError as exc:
            msg = str(exc)
        check(f"{tag}: a lone control named <shared joint>.qx doesn't make the pair refused", not msg, msg)
    if not unreal:
        print("(Unreal's left-handed files not given: only the copies built here were checked)")
except Exception:
    traceback.print_exc(); results.append(False)
finally:
    tmp.cleanup()
print(f"RESULT {sum(results)}/{len(results)} passed")
