"""Headless test: a working copy belongs to one armature in one .blend file.

blender -b --factory-startup --python tests/blender_working_copy_test.py -- <head_a.dna> <head_b.dna> <out_dir>

The Expression and Pose Editors write each edit to a working copy of the DNA next to the .blend file.
MetaHuman Creator names every head head.dna, so the two heads are copied in under that name, in two
folders. No edit may write over a file that another .blend file, another armature or an original uses:
  1. two .blend files in one folder, one character each;
  2. a .blend file saved under another name;
  3. two characters in one .blend file;
  4. a character assembled from a DNA whose name already ends in _edit.
Each edit marks the DNA (its descriptor name), so a working copy shows whose edit it last received.
"""
import shutil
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
from mfb.dna.reader import read_dna  # noqa: E402

head_a, head_b, out = sys.argv[sys.argv.index("--") + 1:][:3]
out = Path(out)
project = out / "project"
project.mkdir(parents=True, exist_ok=True)
src = {}
for key, head, name in (("A", head_a, "head.dna"), ("B", head_b, "head.dna"), ("C", head_a, "head_edit.dna")):
    (out / f"src_{key}").mkdir(exist_ok=True)
    src[key] = out / f"src_{key}" / name
    shutil.copyfile(head, src[key])
results = []


def check(label, cond, detail=""):
    results.append(bool(cond))
    print(f"[{'PASS' if cond else 'FAIL'}] {label}{' - ' + detail if detail else ''}")


def build(key, blend=None):
    arm = assemble(AssembleOptions(head_dna=str(src[key]), name=key, materials=False,
                                   blend_shapes=False))["armatures"]["head"]
    if blend:
        bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    return arm


def edit(arm, mark):
    """Change the working DNA and commit it, as any Pose or Expression Editor edit does."""
    pose_ui.working_dna(arm, "head").descriptor.name = mark
    pose = bpy.context.scene.mfb_pose
    pose.armature, pose.kind = arm, "head"
    pose_ui.commit(bpy.context, mark)
    path = Path(arm["mfb_head_dna"])
    check(f"'{mark}' reaches the live rig", Path(rig.runtime(arm).dna.path) == path
          and rig.runtime(arm).dna.descriptor.name == mark, path.name)
    return path


def mark(path):
    return read_dna(path, geometry=False).descriptor.name


try:
    reset_scene()
    mfb.register()

    # 1. two .blend files in one folder, both characters from a head.dna
    pa = edit(build("A", project / "a.blend"), "edit A")
    bpy.ops.wm.save_mainfile()
    reset_scene()
    pb = edit(build("B", project / "b.blend"), "edit B")
    bpy.ops.wm.save_mainfile()
    check("two .blend files in one folder: two working copies", pa != pb, f"{pa.name}, {pb.name}")
    check("a.blend's working copy keeps a.blend's edit", mark(pa) == "edit A", mark(pa))
    bpy.ops.wm.open_mainfile(filepath=str(project / "a.blend"))
    arm_a = bpy.data.objects["A_head_rig"]
    p = edit(arm_a, "edit A again")
    check("a.blend edits its own working copy in place", p == pa, p.name)
    check("b.blend's working copy keeps b.blend's edit", mark(pb) == "edit B", mark(pb))

    # 2. the .blend file saved under another name
    bpy.ops.wm.save_as_mainfile(filepath=str(project / "a_copy.blend"))
    pc = edit(arm_a, "edit in a_copy")
    check("saved under another name: its own working copy", pc not in (pa, pb), pc.name)
    check("a.blend's working copy keeps a.blend's edit", mark(pa) == "edit A again", mark(pa))
    check("a_copy.blend edits its own working copy in place", edit(arm_a, "edit in a_copy again") == pc)

    # 3. a second character in the same .blend file, also from a head.dna
    pd = edit(build("B"), "edit B in a_copy")
    check("two characters in one .blend: two working copies", pd not in (pa, pb, pc), pd.name)
    check("the first character's working copy keeps its edit", mark(pc) == "edit in a_copy again", mark(pc))
    check("b.blend's working copy keeps b.blend's edit", mark(pb) == "edit B", mark(pb))

    # 4. an original DNA whose name ends in _edit
    original = src["C"].read_bytes()
    pe = edit(build("C"), "edit C")
    check("an original named *_edit.dna is not written", src["C"].read_bytes() == original and pe != src["C"],
          pe.name)
    check("its working copy goes next to the .blend", pe.parent == project, str(pe.parent))
except Exception:
    import traceback
    traceback.print_exc()
    results.append(False)

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
