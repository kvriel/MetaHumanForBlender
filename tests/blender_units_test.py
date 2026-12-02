"""Headless test of characters assembled in centimetres (Units: Centimetres in the Character Assembler).

blender -b --factory-startup --python tests/blender_units_test.py -- <head.dna> <out_dir>

The same head is assembled in metres, then in centimetres. Each time:
- assembly records the units on the armature;
- the live rig gives jawOpen joint translations in the scene's units (100 times larger in centimetres);
- Export DNA with Include Geometry writes an untouched head back at its own size;
- Apply Sculpt of a 3 mm sculpt changes the jawOpen shape by the same amount in the DNA;
- a rig saved before the units were recorded (no property) is told by its skeleton against its DNA, even with a
  bone added by hand far from the others.
Then, in the same session, the centimetre character is deleted and the head assembled again under the same name in
metres: the live rig uses the new units, not those of the rig it cached before. Last, a centimetre rig without the
units recorded takes the name of that metre rig, renamed: it moves in centimetres.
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
from mfb.blender import expression_ui as XU, pose_ui, rig  # noqa: E402
from mfb.blender.assemble import AssembleOptions, assemble  # noqa: E402
from mfb.core import expression as X  # noqa: E402
from mfb.dna.reader import read_dna  # noqa: E402

head_path, out = sys.argv[sys.argv.index("--") + 1:][:2]
out = Path(out); out.mkdir(parents=True, exist_ok=True)
results = []
UNITS = getattr(rig, "PROP_METRES", "mfb_metres")   # what assembly records the units in


def check(label, cond, detail=""):
    results.append(bool(cond))
    print(f"[{'PASS' if cond else 'FAIL'}] {label}{' - ' + detail if detail else ''}")


def largest_translation(arm) -> float:
    return max(pb.location.length for pb in arm.pose.bones)


def edit_bones(arm, fn):
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    fn(arm.data.edit_bones)
    bpy.ops.object.mode_set(mode="OBJECT")


def add_helper(bones):
    b = bones.new("helper")                     # a control of the user's, far from the face (6 units)
    b.head, b.tail = (6.0, 0.0, 0.0), (6.0, 0.0, 0.1)


def assemble_head(name, metres):
    arm = assemble(AssembleOptions(head_dna=head_path, name=name, materials=False,
                                   metres=metres))["armatures"]["head"]
    st = bpy.context.scene.mfb_expr
    st.armature = arm
    bpy.ops.mfb.expr_refresh()
    return arm, st


def run(metres: bool) -> dict:
    """Assemble the head in these units and measure what the issue measured, in millimetres."""
    unit = 1.0 if metres else 100.0             # scene units per metre
    reset_scene()
    bpy.ops.wm.save_as_mainfile(filepath=str(out / f"units_{'m' if metres else 'cm'}.blend"))
    arm, st = assemble_head("M" if metres else "C", metres)
    got = {"recorded": arm.get(UNITS)}
    heads = np.zeros(len(arm.data.bones) * 3, np.float32)
    arm.data.bones.foreach_get("head_local", heads)
    got["span"] = float(np.ptp(heads.reshape(-1, 3), axis=0).max())

    st.expr_index = [e.name for e in st.expressions].index("jawOpen")
    bpy.ops.mfb.expr_preview()
    got["jaw"] = largest_translation(arm) / unit * 1000

    # a rig saved before the units were recorded, with a bone of the user's added: told by its skeleton
    if UNITS in arm:
        del arm[UNITS]
    edit_bones(arm, add_helper)
    rig.clear_cache()
    bpy.ops.mfb.expr_preview()
    got["jaw_legacy"] = largest_translation(arm) / unit * 1000
    edit_bones(arm, lambda bones: bones.remove(bones["helper"]))
    arm[UNITS] = metres
    rig.clear_cache()
    bpy.ops.mfb.expr_preview()

    # Export DNA with Include Geometry, nothing touched: the head is written back at its own size
    head = XU._head_mesh(arm)
    mi = int(head["mfb_mesh_index"])
    copy = read_dna(arm["mfb_head_dna"])
    original = np.array(copy.meshes[mi].positions, np.float64)
    copy.meshes[mi].positions = np.zeros_like(copy.meshes[mi].positions)     # so a head not written shows
    bpy.ops.mfb.expr_neutral()
    got["exported"] = pose_ui.export_geometry(bpy.context, arm, copy)
    written = np.array(copy.meshes[mi].positions, np.float64)
    got["export"] = float(np.ptp(written, axis=0).max() / np.ptp(original, axis=0).max())
    got["export_err"] = float(np.abs(written - original).max())     # DNA units

    # Apply Sculpt: the lower quarter of the face 3 mm forward
    st.expr_index = [e.name for e in st.expressions].index("jawOpen")
    bpy.ops.mfb.expr_preview()
    st.mode = "EXPRESSION"
    bpy.ops.mfb.expr_sculpt()
    sculpt = next(o for o in bpy.context.scene.objects if "mfb_sculpt_for" in o)
    co = np.zeros(len(sculpt.data.vertices) * 3, np.float32)
    sculpt.data.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    co[co[:, 2] < np.percentile(co[:, 2], 25), 1] -= 0.003 * unit
    sculpt.data.vertices.foreach_set("co", co.ravel())
    sculpt.data.update()
    dna = pose_ui.working_dna(arm, "head")
    jaw = next(c for c, e in X.expression_graph(dna).items() if e.name == "jawOpen")
    channel = X.channels_for(dna, jaw)[0]
    before = X.target_delta(dna, mi, channel).copy()
    st.propagation, st.strength = "KEEP", 1.0
    bpy.ops.mfb.expr_apply_sculpt()
    dna = pose_ui.working_dna(arm, "head")
    to_mm = 10.0 if dna.descriptor.translation_unit == "cm" else 1000.0
    got["sculpt"] = float(np.abs(X.target_delta(dna, mi, channel) - before).max()) * to_mm
    return got


def reassembled():
    """The centimetre character deleted, the head assembled again in metres under the same name, in this session
    (the rig cache isn't cleared): jawOpen's largest bone translation, in millimetres, and the armature."""
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    arm, st = assemble_head("C", True)
    st.expr_index = [e.name for e in st.expressions].index("jawOpen")
    bpy.ops.mfb.expr_preview()
    return largest_translation(arm) * 1000, arm


def renamed(metre) -> float:
    """A centimetre rig without the units recorded takes the name of the metre rig the cache holds, renamed:
    jawOpen's largest bone translation, in millimetres."""
    name = metre.name
    arm, st = assemble_head("L", False)
    if UNITS in arm:
        del arm[UNITS]
    metre.name = "renamed"
    arm.name = name
    st.armature = arm
    st.expr_index = [e.name for e in st.expressions].index("jawOpen")
    bpy.ops.mfb.expr_preview()
    return largest_translation(arm) / 100 * 1000


try:
    mfb.register()
    m, cm = run(True), run(False)
    again, metre = reassembled()
    taken = renamed(metre)
    for name, r in (("metres", m), ("centimetres", cm)):
        print(f"{name}: {r}")
    check("assembly records the units on the armature", m["recorded"] is True and cm["recorded"] is False,
          f"{m['recorded']}, {cm['recorded']}")
    check("the live rig moves joints as far in centimetres as in metres",
          m["jaw"] > 1 and abs(cm["jaw"] / m["jaw"] - 1) < 1e-3, f"{m['jaw']:.2f} mm, {cm['jaw']:.2f} mm")
    check("Export DNA geometry writes an untouched head back as it was, in metres and in centimetres",
          m["exported"] > 0 and cm["exported"] > 0 and m["export_err"] < 1e-3 and cm["export_err"] < 1e-3,
          f"{m['export']:.4f} x, {cm['export']:.4f} x the original's size; largest difference "
          f"{m['export_err']:.5f}, {cm['export_err']:.5f}")
    check("a 3 mm sculpt changes the DNA by about 3 mm, in metres and in centimetres",
          abs(m["sculpt"] - 3) < 0.25 and abs(cm["sculpt"] - 3) < 0.25 and abs(cm["sculpt"] / m["sculpt"] - 1) < 0.02,
          f"{m['sculpt']:.2f} mm, {cm['sculpt']:.2f} mm")
    check("a rig without the units recorded, and a bone added by hand far from the others, is told by its skeleton",
          abs(m["jaw_legacy"] - m["jaw"]) < 1e-6 and abs(cm["jaw_legacy"] - cm["jaw"]) < 1e-6,
          f"{m['jaw_legacy']:.2f} mm, {cm['jaw_legacy']:.2f} mm (skeleton spans {m['span']:.2f} and "
          f"{cm['span']:.1f} units)")
    check("a character assembled again in metres under the name of a deleted centimetre one uses metres",
          abs(again / m["jaw"] - 1) < 1e-3, f"{again:.2f} mm, {m['jaw']:.2f} mm")
    check("a centimetre rig without the units recorded, given the name of a metre rig, uses centimetres",
          abs(taken / m["jaw"] - 1) < 1e-3, f"{taken:.2f} mm, {m['jaw']:.2f} mm")
except Exception:
    traceback.print_exc()
    check("the suite ran to the end", False, traceback.format_exc().strip().splitlines()[-1])

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
