"""Headless test of the face board's size in a character assembled in centimetres.

blender -b --factory-startup --python tests/blender_faceboard_units_test.py -- <head.dna in centimetres>

Assembles the head in Metres and then in Centimetres. Measured from the face root, in metres, the face board, its
drawing, the eye aim and the eye aim's limits must be where they are in Metres, and the eye aim 35 cm in front of
the eyes. The knobs must read and drive the rig the same in both units. A copy of the head written in metres (its
translations / 100) must get a board as large, next to its head, as the original's, in either unit.
"""
import sys
import tempfile
import traceback
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _testutil import reset_scene  # noqa: E402
import mfb  # noqa: E402
from mfb.blender import faceboard, rig  # noqa: E402
from mfb.blender.assemble import AssembleOptions, assemble  # noqa: E402
from mfb.dna.reader import read_dna  # noqa: E402
from mfb.dna.writer import write_dna  # noqa: E402

head_path = sys.argv[sys.argv.index("--") + 1]
results = []
JAW = "CTRL_C_jaw.ty"                                  # the jaw knob's opening axis


def check(label, cond, detail=""):
    results.append(bool(cond))
    print(f"[{'PASS' if cond else 'FAIL'}] {label}{' - ' + detail if detail else ''}")


def measure(metres: bool) -> dict:
    """Everything of the board's, from the face root, in metres."""
    size = 1.0 if metres else 100.0                    # scene units per metre
    reset_scene()
    res = assemble(AssembleOptions(head_dna=head_path, name="H", lods={0}, blend_shapes=False, materials=False,
                                   metres=metres))
    arm, board = res["armatures"]["head"], res["face_board"]
    bpy.context.view_layer.update()
    root = arm.matrix_world @ arm.data.bones[rig.FACE_ROOT].head_local

    def at(p) -> np.ndarray:
        return np.array(p - root) / size

    got = {"bones": {pb.name: at(board.matrix_world @ pb.head) for pb in board.pose.bones}}
    drawings = [o for o in bpy.data.objects if o.parent is board and o.type == "MESH"]
    got["drawings"] = {o.name.replace(board.name, ""): np.array([at(o.matrix_world @ Vector(c)) for c in o.bound_box])
                       for o in drawings}
    got["aim"] = {s: at(p) for s, p in (rig.aim_points(arm) or {}).items()}
    eyes = [arm.matrix_world @ arm.data.bones[n].head_local for n in rig.EYE_BONES]
    got["aim_from_eyes"] = np.array(board.matrix_world @ board.pose.bones[faceboard.AIM].head
                                    - (eyes[0] + eyes[1]) / 2) / size

    # an eye ring pushed far past the red frame stays inside it
    ring = board.pose.bones[faceboard.AIM_EYES["L"]]
    ring.location = (10.0, 10.0, 0.0)
    bpy.context.view_layer.update()
    got["ring_clamped"] = at(board.matrix_world @ ring.matrix.translation)
    ring.location = (0.0, 0.0, 0.0)

    # the jaw knob half open: the board reads 0.5 and the jaw turns the same in either unit
    names = list(read_dna(rig.head_dna_path(arm), geometry=False).definition.gui_control_names)
    gi = names.index(JAW)
    bone_index, axis = np.asarray(board[faceboard.PROP_GUI_MAP]).reshape(-1, 2)[gi]
    unit = float(np.asarray(board[faceboard.PROP_GUI_UNITS])[gi])
    knob = board.pose.bones[int(bone_index)]
    loc = list(knob.location); loc[int(axis)] = 0.5 * unit; knob.location = loc
    bpy.context.view_layer.update()
    got["jaw_gui"] = float(faceboard.read_gui(board)[gi])
    rig.update_rig(arm, force=True)
    got["jaw_turn"] = max(pb.rotation_euler.to_quaternion().angle for pb in arm.pose.bones)
    got["board_scale"] = tuple(board.scale)

    # the board and the eye aim follow the head: turned with it, at their size
    follow = arm.pose.bones.get("head") or arm.pose.bones[rig.FACE_ROOT]
    follow.rotation_mode = "XYZ"
    follow.rotation_euler = (0.0, 0.0, 0.4)
    bpy.context.view_layer.update()
    world = board.matrix_world @ board.pose.bones[faceboard.ROOT].matrix
    got["followed"] = at(world.translation)
    got["followed_size"] = world.to_scale()[0] / size
    got["followed_aim"] = at(board.matrix_world @ board.pose.bones[faceboard.AIM].head)
    return got


try:
    mfb.register()
    unit = read_dna(head_path, geometry=False).descriptor.translation_unit
    assert unit == "cm", f"the head DNA must be in centimetres (a MetaHuman Creator head), not {unit}"
    m, cm = measure(True), measure(False)
    check("the face board is scaled to the scene units", np.allclose(cm["board_scale"], 100.0)
          and np.allclose(m["board_scale"], 1.0), f"{m['board_scale']}, {cm['board_scale']}")
    names = sorted(set(m["bones"]) & set(cm["bones"]))
    diff = max(np.abs(m["bones"][n] - cm["bones"][n]).max() for n in names)
    check("every knob and eye aim bone is where it is in Metres, from the face root",
          names and set(m["bones"]) == set(cm["bones"]) and diff < 1e-5,
          f"{len(names)} bones, largest difference {diff * 1000:.3f} mm")
    corner = np.linalg.norm(cm["bones"][faceboard.ROOT])
    check("the board stands as far from the face root as in Metres", abs(corner - np.linalg.norm(m["bones"][faceboard.ROOT])) < 1e-5,
          f"{corner * 100:.1f} cm")
    keys = sorted(m["drawings"])
    ddiff = max((np.abs(m["drawings"][k] - cm["drawings"][k]).max() for k in keys), default=1.0)
    span = max((np.ptp(cm["drawings"][k], axis=0).max() for k in keys), default=0.0)
    check("the board's drawings are as large and where they are in Metres",
          keys and keys == sorted(cm["drawings"]) and ddiff < 1e-5,
          f"{keys}, largest difference {ddiff * 1000:.3f} mm, widest {span * 100:.1f} cm")
    adiff = max(np.abs(m["aim"][s] - cm["aim"][s]).max() for s in "LR") if m["aim"] and cm["aim"] else 1.0
    check("the eyes aim at the same points", adiff < 1e-5,
          f"{np.linalg.norm(cm['aim']['L']) * 100:.1f} cm from the face root, difference {adiff * 1000:.3f} mm")
    rdiff = np.abs(m["ring_clamped"] - cm["ring_clamped"]).max()
    check("an eye ring is held inside the same frame", rdiff < 1e-5, f"difference {rdiff * 1000:.3f} mm")
    check("the jaw knob reads the same and turns the jaw the same",
          abs(m["jaw_gui"] - 0.5) < 1e-4 and abs(cm["jaw_gui"] - 0.5) < 1e-4
          and m["jaw_turn"] > 0.01 and abs(m["jaw_turn"] - cm["jaw_turn"]) < 1e-5,
          f"knob {m['jaw_gui']:.3f}, {cm['jaw_gui']:.3f}; largest bone turn {m['jaw_turn']:.4f}, {cm['jaw_turn']:.4f} rad")
    fdiff = max(np.abs(m[k] - cm[k]).max() for k in ("followed", "followed_aim"))
    check("turned with the head, the board and the eye aim go where they go in Metres, at their size",
          fdiff < 1e-5 and abs(m["followed_size"] - cm["followed_size"]) < 1e-6
          and np.abs(m["followed"] - m["bones"][faceboard.ROOT]).max() > 0.01,
          f"moved {np.linalg.norm(m['followed'] - m['bones'][faceboard.ROOT]) * 100:.1f} cm, difference "
          f"{fdiff * 1000:.3f} mm, size {m['followed_size']:.4f}, {cm['followed_size']:.4f}")
    for unit, g in (("Metres", m), ("Centimetres", cm)):
        check(f"{unit}: the eye aim is 35 cm in front of the eyes", np.allclose(g["aim_from_eyes"], (0, -0.35, 0), atol=1e-5),
              f"{np.round(g['aim_from_eyes'], 5).tolist()} m")

    # a DNA in metres: its board is as large next to its head as a centimetre DNA's, in either unit
    copy = read_dna(head_path)
    copy.definition.neutral_translations = np.asarray(copy.definition.neutral_translations, np.float32) / 100.0
    for mesh in copy.meshes:
        if mesh is not None:
            mesh.positions = np.asarray(mesh.positions, np.float32) / 100.0
    copy.descriptor.translation_unit_id = 1                 # ("cm", "m")
    temp = tempfile.TemporaryDirectory()
    metre_path = write_dna(copy, Path(temp.name) / "head_in_metres.dna")

    def proportions(path, metres):
        """The board's width over the head mesh's, and the eye aim's distance over the distance between the eyes."""
        reset_scene()
        res = assemble(AssembleOptions(head_dna=str(path), name="P", lods={0}, blend_shapes=False, materials=False,
                                       metres=metres))
        arm, board = res["armatures"]["head"], res["face_board"]
        bpy.context.view_layer.update()
        head = min((o for o in res["meshes"] if "mfb_mesh_index" in o), key=lambda o: int(o["mfb_mesh_index"]))
        drawing = next(o for o in bpy.data.objects if o.parent is board and o.name.endswith("_drawing"))

        def width(o):
            return float(np.ptp(np.array([o.matrix_world @ Vector(c) for c in o.bound_box]), axis=0).max())
        eyes = [arm.matrix_world @ arm.data.bones[n].head_local for n in rig.EYE_BONES]
        aim = board.matrix_world @ board.pose.bones[faceboard.AIM].head
        return np.array([width(drawing) / width(head), (aim - (eyes[0] + eyes[1]) / 2).length / (eyes[0] - eyes[1]).length])

    ref = proportions(head_path, True)
    for metres, unit in ((True, "Metres"), (False, "Centimetres")):
        got = proportions(metre_path, metres)
        check(f"{unit}: a metre DNA's board and eye aim are as large next to its head as a centimetre DNA's",
              np.allclose(got, ref, rtol=1e-3), f"board/head {got[0]:.3f}, aim/eyes {got[1]:.3f}; "
              f"centimetre DNA {ref[0]:.3f}, {ref[1]:.3f}")
    reset_scene()
    temp.cleanup()
except Exception:
    traceback.print_exc()
    check("the suite ran to the end", False, traceback.format_exc().strip().splitlines()[-1])

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
