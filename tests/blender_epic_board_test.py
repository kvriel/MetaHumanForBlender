"""Headless test of Epic's face board, read from the user's own MetaHuman for Maya.

blender -b --factory-startup --python tests/blender_epic_board_test.py -- <head.dna> <head_gui.ma>

Builds a head, assembles the board from head_gui.ma and checks that every GUI control has a knob,
that knob positions round-trip to GUI values, that knobs slide the way Epic's sliders point, and
that moving a knob moves the face. The .ma file is the user's own; none of it is kept.
"""
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _testutil import reset_scene  # noqa: E402
from mfb.blender import faceboard, rig  # noqa: E402
from mfb.blender.build import BuildOptions, build_armature, build_mesh  # noqa: E402
from mfb.core.space import Space  # noqa: E402
from mfb.dna.reader import read_dna  # noqa: E402

args = sys.argv[sys.argv.index("--") + 1:]
dna_path, ma_path = args[0], args[1]
faceboard.maya_board_file = lambda: ma_path        # as if the preference pointed at MetaHuman for Maya
fails = []


def check(ok, what):
    print(("[PASS] " if ok else "[FAIL] ") + what)
    if not ok:
        fails.append(what)


reset_scene()
scene = bpy.context.scene
dna = read_dna(dna_path)
space = Space.for_dna(dna)
coll = bpy.data.collections.new("head"); scene.collection.children.link(coll)
arm = build_armature(dna, space, "head_rig", coll)
head = [build_mesh(dna, space, int(i), coll, arm, BuildOptions()) for i in dna.definition.lod_meshes.for_lod(0)][0]
arm["mfb_head_dna"] = str(dna_path)
t = time.perf_counter()
board = rig.setup_rig(arm, coll)
print(f"board in {time.perf_counter() - t:.2f}s")

names = list(dna.definition.gui_control_names)
check(board.get(faceboard.PROP_STYLE) == "epic", "the board is Epic's")
flat = np.asarray(board[faceboard.PROP_GUI_MAP]).reshape(-1, 2)
check((flat[:, 0] >= 0).all(), f"every GUI control has a knob ({len(names)} controls, {len(board.pose.bones)} knobs)")
drawing = next(o for o in bpy.data.objects if o.parent == board and o.type == "MESH")
check(len(drawing.data.polygons) > 1000, f"the drawing has Epic's outlines and labels ({len(drawing.data.polygons)} faces)")
shaped = sum(1 for pb in board.pose.bones if pb.custom_shape and pb.custom_shape.name.startswith("WGT_" + board.name))
check(shaped > 150, f"knobs have Epic's knob shapes ({shaped})")

# knob positions <-> GUI values
rng = np.random.default_rng(1)
lo, hi = np.array([-1.0] * len(names)), np.array([1.0] * len(names))
gui = rng.uniform(0, 1, len(names)).astype(np.float32)
faceboard.write_gui(board, gui)
check(np.allclose(faceboard.read_gui(board), gui, atol=1e-5), "GUI values round-trip through the knobs")
faceboard.write_gui(board, np.zeros(len(names), np.float32))

# a knob slides along its slider: world direction of +1 on a few controls
bpy.context.view_layer.update()
for ctrl, axis in (("CTRL_C_jaw", 1), ("CTRL_L_brow_down", 1), ("CTRL_L_mouth_cornerPull", 1), ("CTRL_L_eye", 0)):
    pb = board.pose.bones[ctrl]
    before = (board.matrix_world @ pb.matrix).translation.copy()
    gi = names.index(ctrl + (".tx" if axis == 0 else ".ty"))
    g = np.zeros(len(names), np.float32); g[gi] = 1.0
    faceboard.write_gui(board, g)
    bpy.context.view_layer.update()
    after = (board.matrix_world @ pb.matrix).translation
    d = after - before
    print(f"  {ctrl} {'tx' if axis == 0 else 'ty'} +1 moves the knob {d.length * 100:.2f} cm toward "
          f"({d.x:+.2f}, {d.y:+.2f}, {d.z:+.2f})")
    check(d.length > 0.005 and abs(d.y) < 1e-6, f"{ctrl} slides in the board's plane")
    faceboard.write_gui(board, np.zeros(len(names), np.float32))

# moving a knob moves the face
bpy.context.view_layer.update()
rig.update_rig(arm, force=True)
dg = bpy.context.evaluated_depsgraph_get()
rest = np.array([v.co for v in head.evaluated_get(dg).data.vertices])
g = np.zeros(len(names), np.float32); g[names.index("CTRL_C_jaw.ty")] = 1.0
faceboard.write_gui(board, g)
bpy.context.view_layer.update()
rig.update_rig(arm, force=True)
dg = bpy.context.evaluated_depsgraph_get()
moved = np.array([v.co for v in head.evaluated_get(dg).data.vertices])
shift = np.linalg.norm(moved - rest, axis=1).max()
check(shift > 0.01, f"opening the jaw on Epic's board moves the face ({shift * 100:.1f} cm)")

print("RESULT", "FAIL" if fails else "PASS")
sys.exit(1 if fails else 0)
