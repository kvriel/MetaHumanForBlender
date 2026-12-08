"""Headless test: the working DNA and the live rig belong to the armature, not to its name.

blender -b --factory-startup --python tests/blender_working_dna_test.py -- <head_a.dna> <head_b.dna> <out_dir>

Two different head DNAs are assembled under the same name, so both armatures are "X_head_rig".
Save MetaHuman DNA must write the DNA of the armature that is open:
  1. a.blend, then b.blend, opened one after the other in the same Blender session;
  2. in b.blend, the character deleted and head A assembled again under the same name.
Each saved file is compared byte for byte with what a fresh Blender writes for that head.
"""
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _testutil import reset_scene  # noqa: E402
import mfb  # noqa: E402
from mfb.blender import pose_ui, rig  # noqa: E402
from mfb.blender.assemble import AssembleOptions, assemble  # noqa: E402
from mfb.core import dna_edit as E  # noqa: E402
from mfb.dna.reader import read_dna  # noqa: E402
from mfb.dna.writer import dna_bytes  # noqa: E402

head_a, head_b, out = sys.argv[sys.argv.index("--") + 1:][:3]
out = Path(out); out.mkdir(parents=True, exist_ok=True)
for old in out.glob("*_edit*.dna"):                     # a working copy left by an earlier run takes the name
    old.unlink()
ARM = "X_head_rig"
results = []


def check(label, cond, detail=""):
    results.append(bool(cond))
    print(f"[{'PASS' if cond else 'FAIL'}] {label}{' - ' + detail if detail else ''}")


def fresh_bytes(path):
    """What Save MetaHuman DNA writes in a Blender that has just started: the file, RBF layers ensured."""
    dna = read_dna(path)
    E.ensure_rbf_layers(dna)
    return dna_bytes(dna)


EXPECTED = {"A": fresh_bytes(head_a), "B": fresh_bytes(head_b)}


def which(data):
    return next((f"head {k}" for k, v in EXPECTED.items() if v == data), "neither head")


def build(head, blend):
    arm = assemble(AssembleOptions(head_dna=head, name="X", materials=False, blend_shapes=False))["armatures"]["head"]
    bpy.context.scene.mfb_expr.armature = arm
    if blend:
        bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    return arm


def save_dna(name):
    path = out / name
    path.unlink(missing_ok=True)
    bpy.context.scene.mfb_expr.file_path = str(path)
    bpy.ops.mfb.expr_save_dna()
    return path.read_bytes()


try:
    check("the two heads are different DNAs", EXPECTED["A"] != EXPECTED["B"])
    reset_scene()
    mfb.register()
    check("a.blend: armature named X_head_rig", build(head_a, out / "a.blend").name == ARM)
    reset_scene()
    check("b.blend: armature named X_head_rig", build(head_b, out / "b.blend").name == ARM)

    # 1. two files with the same armature name, opened one after the other
    bpy.ops.wm.open_mainfile(filepath=str(out / "a.blend"))
    got = save_dna("a_saved.dna")
    check("a.blend saves head A", got == EXPECTED["A"], which(got))
    bpy.ops.wm.open_mainfile(filepath=str(out / "b.blend"))
    got = save_dna("b_saved.dna")
    check("b.blend, opened after a.blend, saves head B", got == EXPECTED["B"], which(got))
    arm = bpy.data.objects[ARM]
    check("b.blend: live rig runs head B", Path(rig.runtime(arm).dna.path) == Path(head_b),
          Path(rig.runtime(arm).dna.path).name)

    # 2. same file: delete the character, assemble the other head under the same name. Unpack first, so the
    #    working DNA in memory is head B whatever step 1 left there.
    pose = bpy.context.scene.mfb_pose
    pose.armature, pose.kind = arm, "head"
    bpy.ops.mfb.pose_unpack()
    got = save_dna("b_unpacked_saved.dna")
    check("b.blend after Unpack RigLogic saves head B", got == EXPECTED["B"], which(got))
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    arm = build(head_a, None)
    check("re-assembled armature reuses the name", arm.name == ARM, arm.name)
    got = save_dna("b_reassembled_saved.dna")
    check("re-assembled under the same name: saves head A", got == EXPECTED["A"], which(got))
    check("re-assembled under the same name: live rig runs head A", Path(rig.runtime(arm).dna.path) == Path(head_a),
          Path(rig.runtime(arm).dna.path).name)

    # 3. the working DNA stays in memory between edits
    dna = pose_ui.working_dna(arm, "head")
    check("working DNA is kept between calls", pose_ui.working_dna(arm, "head") is dna)
    pose.armature, pose.kind = arm, "head"
    pose_ui.commit(bpy.context, "test commit")
    edit_path = Path(arm["mfb_head_dna"])
    check("commit writes the working copy", edit_path.stem.endswith("_edit") and edit_path.is_file(), edit_path.name)
    check("commit writes head A into the working copy", edit_path.read_bytes() == EXPECTED["A"],
          which(edit_path.read_bytes()))
    check("working DNA is kept after a commit", pose_ui.working_dna(arm, "head") is dna)
    check("live rig reads the working copy", Path(rig.runtime(arm).dna.path) == edit_path,
          Path(rig.runtime(arm).dna.path).name)
    got = save_dna("after_commit_saved.dna")
    check("saved DNA matches the working copy", got == edit_path.read_bytes(), f"{len(got)} bytes")
except Exception:
    import traceback
    traceback.print_exc()
    results.append(False)

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
