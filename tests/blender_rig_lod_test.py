"""Headless test: changing the Face Rig LOD puts the joints the new LOD doesn't drive at rest.

blender -b --factory-startup --python tests/blender_rig_lod_test.py -- <archetype_folder>

A head and body on one skeleton. The face is posed at LOD 0 through its raw attributes, then the rig's LOD goes to
a lower one. Joints only LOD 0 drives must not keep LOD 0's pose; joints the new LOD drives keep being driven, and
bones the body rig drives are left to it.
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
from mfb.blender import rig  # noqa: E402
from mfb.blender.assemble import AssembleOptions, assemble, scan_folder  # noqa: E402
from mfb.core.riglogic import RigLogic  # noqa: E402

folder = sys.argv[sys.argv.index("--") + 1]
reset_scene()
mfb.register()
results = []


def check(label, cond, detail=""):
    results.append(bool(cond))
    print(f"[{'PASS' if cond else 'FAIL'}] {label}{' - ' + detail if detail else ''}")


def at_rest(pb) -> bool:
    return (max(abs(v) for v in (*pb.location, *pb.rotation_euler)) < 1e-6
            and max(abs(v - 1.0) for v in pb.scale) < 1e-6)


def set_raw(arm, rt, value):
    root = arm.pose.bones[rig.FACE_ROOT]
    for attr in rt.raw_attrs:
        root[attr] = value
    rig.update_rig(arm, force=True)


def driven_at(rt, lod) -> set[int]:
    driven = rig._driven(RigLogic(rt.dna, lod), rt.dna.definition.joint_names)
    return set(rt.bone_idx[driven[rt.joint_idx]].tolist())


try:
    scan = scan_folder(folder)
    res = assemble(AssembleOptions(head_dna=scan.head, body_dna=scan.body, name="L", materials=False))
    arm = res["armatures"]["head"]
    check("head and body share one skeleton", arm == res["armatures"].get("body"))
    arm[rig.PROP_DRIVE] = "RAW"
    arm[rig.PROP_LOD] = 0
    rt = rig.runtime(arm, "head")
    lods = rt.dna.descriptor.lod_count
    pbs = arm.pose.bones
    body = rig.driven_bones(rig.runtime(arm, "body")) if arm.get(rig.PROP_BODY_RIG) else set()
    low = next((lod for lod in range(1, lods) if driven_at(rt, 0) - driven_at(rt, lod) - body), None)
    check("a lower LOD drives fewer face joints", low is not None, f"{lods} LODs")
    gone = sorted(driven_at(rt, 0) - driven_at(rt, low) - body)
    kept = sorted(driven_at(rt, low) - body)

    set_raw(arm, rt, 0.6)
    posed = [i for i in gone if not at_rest(pbs[i])]
    check("at LOD 0, an expression moves joints only LOD 0 drives", len(posed) > len(gone) // 2,
          f"{len(posed)} of {len(gone)} moved")
    body_pose = {i: rig.pose_transforms(pbs[i]) for i in body}

    arm[rig.PROP_LOD] = low
    rig.update_rig(arm, force=True)
    check(f"at LOD {low}, joints only LOD 0 drives are at rest",
          all(at_rest(pbs[i]) for i in gone), f"{sum(not at_rest(pbs[i]) for i in gone)} still posed")
    check(f"and the joints LOD {low} drives still move", any(not at_rest(pbs[i]) for i in kept))
    check("bones the body rig drives are as the body rig left them",
          all(np.allclose(rig.pose_transforms(pbs[i]), v, atol=1e-6) for i, v in body_pose.items()))

    set_raw(arm, rt, 0.0)
    face = driven_at(rt, 0) - body
    check(f"back to neutral at LOD {low}, the whole face is at rest", all(at_rest(pbs[i]) for i in face),
          f"{sum(not at_rest(pbs[i]) for i in face)} still posed")

    set_raw(arm, rt, 0.6)
    arm[rig.PROP_LOD] = 0
    rig.update_rig(arm, force=True)
    check("back at LOD 0, those joints are driven again", len([i for i in gone if not at_rest(pbs[i])]) == len(posed))

    # a joint posed by hand after the rig last wrote it (as while the face rig doesn't run) keeps that pose
    hand = pbs[gone[0]]
    hand.rotation_euler = (0.3, 0.0, 0.0)
    arm[rig.PROP_LOD] = low
    rig.update_rig(arm, force=True)
    check(f"a joint posed by hand before the change to LOD {low} keeps that pose",
          abs(hand.rotation_euler.x - 0.3) < 1e-6, f"{hand.name} at {hand.rotation_euler.x:.3f}")
    check("while the others go to rest", all(at_rest(pbs[i]) for i in gone[1:]),
          f"{sum(not at_rest(pbs[i]) for i in gone[1:])} still posed")
except Exception:
    traceback.print_exc()
    results.append(False)

print(f"\n{sum(results)}/{len(results)} checks passed")
