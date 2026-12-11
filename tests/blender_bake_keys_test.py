"""Headless test of Bake Rig Animation's keys, with a stand-in rig: needs no Epic data.

blender -b --factory-startup --python-exit-code 1 --python tests/blender_bake_keys_test.py -- <out_dir>

Two characters, A and B, each an armature with a driver bone the user animates, two bones the "rig" drives, and a
head mesh with shape keys and wrinkle values. A stand-in for rig.update_rig writes known functions of the driver
bone's rotation, as the real rigs write theirs (tests/blender_bake_test.py runs the real ones, with Epic's DNA).
Checks: the bake keys what the rig wrote on every frame; the user's action is untouched; a channel that doesn't move
gets one key; the frame and unkeyed edits come back; a new bake replaces only the bake's actions; a stopped or failed
bake changes nothing; two characters bake on their own; Un-bake removes one character's bake; a channel the user's
action keys too is counted; and the saved file, opened by a Blender without the extension, plays the baked values.
"""
import json
import subprocess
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
from mfb.blender import bake, rig  # noqa: E402

out = Path(sys.argv[sys.argv.index("--") + 1:][0])
out.mkdir(parents=True, exist_ok=True)
results = []


def check(label, cond, detail=""):
    results.append(bool(cond))
    print(f"[{'PASS' if cond else 'FAIL'}] {label}{' - ' + str(detail) if detail else ''}")


def expected(x: float) -> dict:
    """What the stand-in rig writes for a driver rotation x."""
    return {"out1.location": (x, 2 * x, 0.0), "out1.rotation_euler": (0.0, 0.5 * x, 0.0),
            "out2.scale": (1 + x, 1.0, 1.0), "k1": x, "k2": 0.25, "wm_a": x * x, "wm_b": 0.0}


FAIL_AT = {"frame": None}


def fake_update_rig(arm, force=False, baked_too=False):
    if rig.baked(arm) and not baked_too:             # as rig.update_rig: a baked character's rigs don't run
        return False
    if FAIL_AT["frame"] is not None and bpy.context.scene.frame_current == FAIL_AT["frame"]:
        raise rig.RigUpdateError([("face", RuntimeError("stand-in failure"))])
    e = expected(arm.pose.bones["drv"].rotation_euler.x)
    pbs = arm.pose.bones
    pbs["out1"].location = e["out1.location"]
    pbs["out1"].rotation_euler = e["out1.rotation_euler"]
    pbs["out2"].location = (0.0, 0.0, 0.0)
    pbs["out2"].rotation_euler = (0.0, 0.0, 0.0)
    pbs["out2"].scale = e["out2.scale"]
    head = HEADS[arm.name]
    kb = head.data.shape_keys.key_blocks
    kb["k1"].value, kb["k2"].value = e["k1"], e["k2"]
    head["wm_a"], head["wm_b"] = e["wm_a"], e["wm_b"]
    arm[rig.PROP_MAPS] = {"a": e["wm_a"]}
    rt = rig.cached_runtime(arm, "head")
    if rt is not None:
        rt.written = (np.array([1, 2]), np.full((2, 9), e["wm_a"], np.float32))
    return True


def fake_targets(arm):
    pbs = list(arm.pose.bones)
    head = HEADS[arm.name]
    return {"bones": [pbs.index(arm.pose.bones["out1"]), pbs.index(arm.pose.bones["out2"])],
            "keys": {head.data.shape_keys: head}, "maps": {head: ["wm_a", "wm_b"]}}


HEADS = {}


def character(name: str):
    arm = bpy.data.objects.new(name, bpy.data.armatures.new(name))
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    for i, b in enumerate(("drv", "out1", "out2")):
        eb = arm.data.edit_bones.new(b)
        eb.head, eb.tail = (i, 0, 0), (i, 0, 1)
    bpy.ops.object.mode_set(mode="OBJECT")
    for pb in arm.pose.bones:
        pb.rotation_mode = "XYZ"
    arm[rig.PROP_RIG] = True
    me = bpy.data.meshes.new(f"{name}_head")
    me.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
    head = bpy.data.objects.new(f"{name}_head", me)
    bpy.context.scene.collection.objects.link(head)
    head.parent = arm
    head["mfb_wrinkles"] = True
    head.shape_key_add(name="Basis")
    head.shape_key_add(name="k1")
    head.shape_key_add(name="k2")
    HEADS[name] = head
    drv = arm.pose.bones["drv"]                     # the user's animation: the rig's input
    for f, x in ((1, 0.0), (10, 0.9)):
        drv.rotation_euler.x = x
        drv.keyframe_insert("rotation_euler", index=0, frame=f)
    return arm


def user_keys(arm) -> list:
    """Every key of the armature's own action, to see it untouched."""
    act = arm.animation_data.action
    bags = [s.channelbag(arm.animation_data.action_slot) for l in act.layers for s in l.strips] \
        if hasattr(act, "layers") else [act]
    return sorted((fc.data_path, fc.array_index, tuple(round(v, 6) for k in fc.keyframe_points for v in k.co))
                  for b in bags if b is not None for fc in b.fcurves)


def bake_state() -> list:
    return sorted((a.name, a[bake.PROP_BAKE].name if a.get(bake.PROP_BAKE) else "") for a in bpy.data.actions)


def run(op, **kw):
    """An operator's result, or {"ERROR": message} when it reports an error (which raises from Python)."""
    try:
        return op(**kw)
    except RuntimeError as exc:
        return {"ERROR": str(exc)}


def outputs(arm) -> dict:
    pbs, head = arm.pose.bones, HEADS[arm.name]
    kb = head.data.shape_keys.key_blocks
    return {"drv": pbs["drv"].rotation_euler.x, "out1.location": tuple(pbs["out1"].location),
            "out1.rotation_euler": tuple(pbs["out1"].rotation_euler), "out2.scale": tuple(pbs["out2"].scale),
            "k1": kb["k1"].value, "k2": kb["k2"].value, "wm_a": head["wm_a"], "wm_b": head["wm_b"]}


def close(a, b, tol=1e-5) -> bool:
    if isinstance(a, (tuple, list)):
        return len(a) == len(b) and all(close(x, y, tol) for x, y in zip(a, b))
    return abs(a - b) <= tol


def matches(o: dict) -> bool:
    e = expected(o["drv"])
    return all(close(o[k], e[k]) for k in e)


real = (rig.update_rig, bake.targets)
try:
    reset_scene()
    mfb.register()
    rig.update_rig = fake_update_rig
    bake.targets = fake_targets
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 1, 10
    a, b = character("A"), character("B")
    keys_a, keys_b = user_keys(a), user_keys(b)

    scene.frame_set(4)
    a.pose.bones["drv"].rotation_euler.y = 0.3      # an edit nobody keyed
    with rig.handlers_paused():                     # an output edited by hand: the bake shows instead of it
        a.pose.bones["out1"].location.x = 7.0
    r = bpy.ops.mfb.bake_rig(armature="A")
    check("Bake on A finishes", r == {"FINISHED"})
    check("the frame and an unkeyed edit come back", scene.frame_current == 4
          and close(a.pose.bones["drv"].rotation_euler.y, 0.3), scene.frame_current)
    check("the frame shows the new bake at once, no frame change needed", matches(outputs(a))
          and not close(a.pose.bones["out1"].location.x, 7.0), outputs(a))
    check("A's own action is untouched and still A's", user_keys(a) == keys_a and a.animation_data.action
          and not a.animation_data.action.get(bake.PROP_BAKE))
    acts = [n for n, owner in bake_state() if owner == "A"]
    check("three actions for A: armature, shape keys, wrinkles", len(acts) == 3, acts)
    check("each plays from an MFB Bake track", all(
        any(t.name == bake.TRACK for t in idb.animation_data.nla_tracks)
        for idb in (a, HEADS["A"], HEADS["A"].data.shape_keys)))
    check("A's bake range is the scene's", bake.baked(a) == (1, 10), bake.baked(a))

    with rig.handlers_paused():                     # the keys alone, the rig not running
        ok = []
        for f in range(1, 11):
            scene.frame_set(f)
            ok.append(matches(outputs(a)))
        scene.frame_set(4)
    check("with the rig held, every frame plays what the rig wrote", all(ok), ok)

    def fcurves_of(idb):
        st = next(s for t in idb.animation_data.nla_tracks if t.name == bake.TRACK for s in t.strips)
        act = st.action
        if hasattr(act, "layers"):
            return list(act.layers[0].strips[0].channelbag(st.action_slot).fcurves)
        return list(act.fcurves)

    fcs = {(fc.data_path, fc.array_index): fc for fc in fcurves_of(a)}
    moving = fcs[('pose.bones["out1"].location', 0)]
    check("a moving channel has a key per frame, linear", len(moving.keyframe_points) == 10
          and all(k.interpolation == "LINEAR" for k in moving.keyframe_points))
    check("a channel that doesn't move has one key", len(fcs[('pose.bones["out1"].location', 2)].keyframe_points) == 1)
    check("nine channels per driven bone", len(fcs) == 18, len(fcs))
    shape = {fc.data_path: fc for fc in fcurves_of(HEADS["A"].data.shape_keys)}
    check("shape keys but the reference keyed, the still one once",
          set(shape) == {'key_blocks["k1"].value', 'key_blocks["k2"].value'}
          and len(shape['key_blocks["k2"].value'].keyframe_points) == 1, sorted(shape))

    r = bpy.ops.mfb.bake_rig(armature="A", frame_start=1, frame_end=5)
    acts2 = [n for n, owner in bake_state() if owner == "A"]
    check("baking again replaces A's bake, and only it, under the same names", r == {"FINISHED"} and acts2 == acts
          and bake.baked(a) == (1, 5) and user_keys(a) == keys_a
          and sum(t.name == bake.TRACK for t in a.animation_data.nla_tracks) == 1, acts2)

    job = bake.Bake(b, scene, 1, 10)
    while job.step():
        pass
    job.finish()
    check("B bakes on its own; A's bake stays", [n for n, o in bake_state() if o == "A"] == acts2
          and len([n for n, o in bake_state() if o == "B"]) == 3)
    check("B's own action is untouched", user_keys(b) == keys_b)

    def state():
        return (bake_state(), bake.baked(a), bake.baked(b), [t.name for t in a.animation_data.nla_tracks],
                [t.name for t in b.animation_data.nla_tracks], scene.frame_current)

    before = state()
    out2 = b.pose.bones["out2"]                     # B's own action keys a bone the rig drives, to another value
    out2.location.x = 5.0
    out2.keyframe_insert("location", index=0, frame=1)
    r = run(bpy.ops.mfb.bake_rig, armature="B")
    check("a bake its own action would play over is refused, nothing changed",
          "own action" in r.get("ERROR", "") and 'pose.bones["out2"].location' in r.get("ERROR", "")
          and state() == before, r)
    act = b.animation_data.action
    bags = [st.channelbag(b.animation_data.action_slot) for ly in act.layers for st in ly.strips] \
        if hasattr(act, "layers") else [act]
    for bag in bags:
        fc = bag.fcurves.find('pose.bones["out2"].location', index=0)
        if fc is not None:
            bag.fcurves.remove(fc)
    out2.location.x = 0.0
    check("B's own action is as it was again", user_keys(b) == keys_b)

    shapes = HEADS["A"].data.shape_keys.animation_data
    shapes.use_nla = False
    r = run(bpy.ops.mfb.bake_rig, armature="A")
    shapes.use_nla = True
    check("a bake whose track wouldn't play (NLA off) is refused, nothing changed",
          "NLA turned off" in r.get("ERROR", "") and state() == before, r)
    mine = a.animation_data.nla_tracks.new()
    mine.name = "mine"
    mine.is_solo = True
    r = run(bpy.ops.mfb.bake_rig, armature="A")
    mine.is_solo = False
    a.animation_data.nla_tracks.remove(mine)
    check("a bake under another soloed track is refused, nothing changed",
          "soloed" in r.get("ERROR", "") and state() == before, r)

    with rig.handlers_paused():                     # outputs of A edited by hand
        a.pose.bones["out1"].location.x = 7.0
        HEADS["A"].data.shape_keys.key_blocks["k1"].value = 0.77
        HEADS["A"]["wm_a"] = 0.5
    job = bake.Bake(a, scene, 1, 10)
    for _ in range(3):
        job.step()
    job.cancel()
    got = (a.pose.bones["out1"].location.x, HEADS["A"].data.shape_keys.key_blocks["k1"].value, HEADS["A"]["wm_a"])
    check("a stopped bake changes nothing, hand edits of outputs included", state() == before
          and close(got, (7.0, 0.77, 0.5)), (state() == before, got))
    FAIL_AT["frame"] = 6
    r = run(bpy.ops.mfb.bake_rig, armature="A")
    FAIL_AT["frame"] = None
    check("a bake the rig fails during changes nothing", "frame 6, nothing changed" in r.get("ERROR", "")
          and state() == before, r)
    put = bake._put

    def failing_put(fc, frames, values):
        if fc.data_path.startswith("key_blocks"):
            raise RuntimeError("stand-in write failure")
        return put(fc, frames, values)

    bake._put = failing_put
    try:
        r = run(bpy.ops.mfb.bake_rig, armature="A")
    finally:
        bake._put = put
    check("a bake that fails while writing keeps the old bake and leaves nothing of the new",
          "nothing changed" in r.get("ERROR", "") and state() == before
          and len(bpy.data.actions) == len(before[0]), r)
    a[rig.PROP_EDITING] = "head"
    r = run(bpy.ops.mfb.bake_rig, armature="A")
    del a[rig.PROP_EDITING]
    check("no bake while the Pose Editor holds the rig", "Pose Editor" in r.get("ERROR", "") and state() == before)
    other = bpy.data.scenes.new("Other")
    with bpy.context.temp_override(scene=other):
        r = run(bpy.ops.mfb.bake_rig, armature="A")
    bpy.data.scenes.remove(other)
    check("no bake of a character from another scene", "isn't in the scene" in r.get("ERROR", "")
          and state() == before, r)
    strip = bake._strip

    def failing_strip(track, act, slot, start):
        raise RuntimeError("stand-in strip failure")

    bake._strip = failing_strip
    try:
        r = run(bpy.ops.mfb.bake_rig, armature="A")
    finally:
        bake._strip = strip
    check("a bake that fails once a track exists leaves no track or action behind",
          "nothing changed" in r.get("ERROR", "") and state() == before and len(bpy.data.actions) == len(before[0]), r)
    record = bake._record

    def failing_record(*args):
        raise RuntimeError("stand-in record failure")

    shown = outputs(a)
    bake._record = failing_record
    try:
        r = run(bpy.ops.mfb.bake_rig, armature="A")
    finally:
        bake._record = record
    check("a bake that fails recording itself keeps the old bake, its record and what it shows",
          "nothing changed" in r.get("ERROR", "") and state() == before and len(bpy.data.actions) == len(before[0])
          and len(bake._bake_strips(a)) == 3 and outputs(a) == shown, (r, outputs(a), shown))

    class StuckName:                                # a track whose name can't be set, last of the old bake's
        name = "stuck"

        def __setattr__(self, key, value):
            raise RuntimeError("stand-in rename failure")

    class Loose:
        mute, action = False, None

    found = bake._bake_strips(a)
    real_strips = bake._bake_strips
    bake._bake_strips = lambda arm: found + [(a, StuckName(), Loose())]
    try:
        r = run(bpy.ops.mfb.bake_rig, armature="A")
    finally:
        bake._bake_strips = real_strips
    check("a bake that can't step the old one aside gives its names and mutes back",
          "nothing changed" in r.get("ERROR", "") and state() == before and len(bake._bake_strips(a)) == 3
          and not any(st.mute for _, _, st in bake._bake_strips(a)), r)
    a["mfb_rig_lod"] = 0                            # an animated Face Rig LOD: other bones part way
    a.keyframe_insert('["mfb_rig_lod"]', frame=1)
    a["mfb_rig_lod"] = 1
    a.keyframe_insert('["mfb_rig_lod"]', frame=6)
    r = run(bpy.ops.mfb.bake_rig, armature="A")
    a.keyframe_delete('["mfb_rig_lod"]', frame=1)
    a.keyframe_delete('["mfb_rig_lod"]', frame=6)
    del a["mfb_rig_lod"]
    check("a bake over an animated Face Rig LOD is refused, nothing changed",
          "LOD of A changes at frame" in r.get("ERROR", "") and state() == before and user_keys(a) == keys_a, r)
    own_track = next(t for t in a.animation_data.nla_tracks if t.name == bake.TRACK)
    own_track.is_solo = True
    r = run(bpy.ops.mfb.bake_rig, armature="A")
    own_track.is_solo = False
    check("a bake whose old track is soloed is refused", "soloed" in r.get("ERROR", "") and state() == before, r)
    k1 = HEADS["A"].data.shape_keys.key_blocks["k1"]
    k1.driver_add("value").driver.expression = "0.3"
    r = run(bpy.ops.mfb.bake_rig, armature="A")
    k1.driver_remove("value")
    check("a bake a driver would play over is refused", "driver on key_blocks" in r.get("ERROR", "")
          and state() == before, r)
    for op in (bpy.ops.mfb.bake_rig, bpy.ops.mfb.unbake_rig):
        r = run(op, armature="Gone")
        check(f"{op.idname()} with a name that isn't a character does nothing", "ERROR" in r and state() == before, r)
    rig._runtimes[(rig.owner_key(a), "head")] = type("RT", (), {"last_key": b"before", "written": (
        np.array([1, 2]), np.zeros((2, 9), np.float32))})()
    a[rig.PROP_MAPS] = {"a": -1.0}
    job = bake.Bake(a, scene, 1, 10)
    for _ in range(4):
        job.step()
    job.cancel()
    rt = rig.cached_runtime(a, "head")
    check("a stopped bake gives the rig back what it had written and ran with", rt.last_key == b"before"
          and not rt.written[1].any() and a[rig.PROP_MAPS].to_dict() == {"a": -1.0},
          (rt.last_key, a[rig.PROP_MAPS].to_dict()))
    del rig._runtimes[(rig.owner_key(a), "head")]
    r = bpy.ops.mfb.bake_rig(armature="A", frame_start=7, frame_end=7)
    check("a one-frame bake", r == {"FINISHED"} and bake.baked(a) == (7, 7))
    track = next(t for t in a.animation_data.nla_tracks if t.name == bake.TRACK)
    again = a.animation_data.nla_tracks.new()                   # the user repeats the baked action on a track of theirs
    again.name = "repeat"
    again.strips.new("repeat", 30, track.strips[0].action)
    r = bpy.ops.mfb.bake_rig(armature="A", frame_start=7, frame_end=7)
    kept = a.animation_data.nla_tracks.get("repeat")
    check("a new bake keeps a user's strip playing the old baked action, and that action",
          r == {"FINISHED"} and kept is not None and len(kept.strips) == 1 and kept.strips[0].action is not None
          and kept.strips[0].action.name in bpy.data.actions
          and sum(t.name == bake.TRACK for t in a.animation_data.nla_tracks) == 1, [t.name for t in a.animation_data.nla_tracks])
    a.animation_data.nla_tracks.remove(kept)
    ours = next(t for t in a.animation_data.nla_tracks if t.name == bake.TRACK)
    ours_act = ours.strips[0].action
    ours_name, ours_strip = ours_act.name, ours.strips[0].name
    again = a.animation_data.nla_tracks.new()        # the user repeats the baked action, then deletes the bake's strip
    again.name = "repeat"
    again.strips.new("repeat", 30, ours_act)
    a.animation_data.nla_tracks.remove(ours)
    r = run(bpy.ops.mfb.unbake_rig, armature="A")
    check("Un-bake leaves a user's strip once the bake's own is gone, and says so",
          "no strip is the one the bake made" in r.get("ERROR", "") and bake.baked(a) == (7, 7)
          and len(again.strips) == 1 and again.strips[0].action == ours_act, r)
    ours = a.animation_data.nla_tracks.new()        # the bake's strip back, renamed: no telling it from a copy
    ours.name = "renamed"
    ours.strips.new("renamed", 7, ours_act)
    a.animation_data.nla_tracks.remove(again)
    r = run(bpy.ops.mfb.unbake_rig, armature="A")
    check("Un-bake leaves a renamed bake strip and says so", "no strip is the one the bake made" in r.get("ERROR", "")
          and bake.baked(a) == (7, 7) and a.animation_data.nla_tracks.get("renamed") is not None, r)
    ours.name, ours.strips[0].name = bake.TRACK, ours_strip
    r = run(bpy.ops.mfb.unbake_rig, armature="A")
    check("with its names back, Un-bake removes it", r == {"FINISHED"} and bake.baked(a) is None
          and a.animation_data.nla_tracks.get(bake.TRACK) is None and ours_name not in bpy.data.actions, r)
    r = bpy.ops.mfb.bake_rig(armature="A", frame_start=7, frame_end=7)
    shared = bpy.data.objects.new("C_head", HEADS["A"].data)    # B wears A's head mesh: one set of shape keys
    scene.collection.objects.link(shared)
    shared.parent = b
    before = state()
    r = run(bpy.ops.mfb.bake_rig, armature="A")
    bpy.data.objects.remove(shared)
    check("a bake of shape keys another character shares is refused", "shared with B" in r.get("ERROR", "")
          and state() == before, r)

    track = next(t for t in a.animation_data.nla_tracks if t.name == bake.TRACK)
    baked_act = track.strips[0].action
    baked_name = baked_act.name
    track.strips.new("mine", 50, a.animation_data.action)       # a strip of the user's on the bake track
    c = bpy.data.objects.new("C", None)
    scene.collection.objects.link(c)
    c.animation_data_create()
    c.animation_data.action = baked_act                         # and another object playing the baked action
    r = bpy.ops.mfb.unbake_rig(armature="A")
    left = [t for t in a.animation_data.nla_tracks if t.name == bake.TRACK]
    check("Un-bake keeps a user strip on the bake track and an action something else plays",
          r == {"FINISHED"} and len(left) == 1 and [st.name for st in left[0].strips] == ["mine"]
          and baked_act.name in bpy.data.actions and c.animation_data.action == baked_act
          and len([1 for _, o in bake_state() if o == "A"]) == 1 and bake.baked(a) is None)
    a.animation_data.nla_tracks.remove(left[0])
    bpy.data.objects.remove(c)
    r = bpy.ops.mfb.bake_rig(armature="A", frame_start=7, frame_end=7)
    check("baking again then drops the baked action nothing plays any more, and names the new ones as before",
          r == {"FINISHED"} and sorted(n for n, o in bake_state() if o == "A")
          == ["MFB_bake_A", "MFB_bake_A_A_head_shapes", "MFB_bake_A_A_head_wrinkles"], (baked_name, bake_state()))

    b.pose.bones["drv"].rotation_euler.x += 0.5     # by hand on baked B: its rig doesn't run, the keys stay
    bpy.context.view_layer.update()
    held = outputs(b)
    check("a control moved on a baked character doesn't move its outputs", not matches(held), held)
    r = bpy.ops.mfb.unbake_rig(armature="B")
    unbaked_b = r
    check("Un-bake: the rig runs again at once, from the controls as they are now", matches(outputs(b))
          and outputs(b) != held, outputs(b))
    check("Un-bake removes B's bake and leaves A's", r == {"FINISHED"} and not [1 for _, o in bake_state() if o == "B"]
          and bake.baked(b) is None and len([1 for _, o in bake_state() if o == "A"]) == 3
          and not any(t.name == bake.TRACK for t in b.animation_data.nla_tracks) and user_keys(b) == keys_b)

    with rig.handlers_paused():                     # another character, not baked: a hand edit of its output
        b.pose.bones["out1"].location.x = 9.0
    job = bake.Bake(a, scene, 1, 10)
    job.step()
    job.cancel()
    check("a stopped bake leaves another character as it was", close(b.pose.bones["out1"].location.x, 9.0),
          b.pose.bones["out1"].location.x)
    scene.frame_set(4)                              # A baked, B not: the handlers on, the controls moved by hand
    before_a = outputs(a)
    a.pose.bones["drv"].rotation_euler.x += 0.25
    b.pose.bones["drv"].rotation_euler.x += 0.25
    bpy.context.view_layer.update()
    after_a = outputs(a)
    check("the live rig leaves the baked character alone", {k: v for k, v in after_a.items() if k != "drv"}
          == {k: v for k, v in before_a.items() if k != "drv"}, (before_a, after_a))
    check("... and runs the one that isn't baked", matches(outputs(b)), outputs(b))
    scene.frame_set(4)

    labels, ops = [], []

    class Layout:
        def __getattr__(self, name):
            return lambda *args, **kw: self

        def label(self, text="", **kw):
            labels.append(text)

        def operator(self, idname, **kw):
            ops.append(idname)
            return type("Op", (), {})()

    from mfb.blender import ui
    ui.MFB_PT_face.draw(type("P", (), {"layout": Layout()})(), bpy.context)
    with rig.handlers_paused():
        scene.frame_set(7, subframe=0.5)            # half a frame past the bake's last frame
    labels_at, ops_at = len(labels), len(ops)
    ui.MFB_PT_face.draw(type("P", (), {"layout": Layout()})(), bpy.context)
    del ops[ops_at:]
    check("the panel flags a playhead half a frame past the bake", any(
        "Frame 7.5 is outside the bake" in t and "last" in t for t in labels[labels_at:]), labels[labels_at:])
    del labels[labels_at:]
    with rig.handlers_paused():
        scene.frame_set(4)
    check("the Face Rig panel offers Bake on both, Un-bake on the baked one",
          ops.count("mfb.bake_rig") == 2 and ops.count("mfb.unbake_rig") == 1
          and any("Baked frames 7-7" in t for t in labels), (ops, labels))
    check("... says the baked one plays its bake, and that frame 4 is outside it",
          labels.count("Playing baked animation: Un-bake to edit") == 1
          and any("Frame 4 is outside the bake" in t and "first" in t for t in labels), labels)

    r = run(bpy.ops.mfb.set_drive, armature="A", mode="RAW")
    check("a baked character refuses another drive mode", "Un-bake" in r.get("ERROR", "")
          and a.get(rig.PROP_DRIVE, "BOARD") == "BOARD", r)
    from mfb.blender import expression_ui, pose_ui

    def refused(cls):
        return cls.execute.__qualname__.startswith("refuse_baked")

    def editor_ops(module, base):
        return [c for c in vars(module).values() if isinstance(c, type) and issubclass(c, base) and c is not base
                and "execute" in c.__dict__]

    pose_ops, expr_ops = editor_ops(pose_ui, pose_ui._PoseOp), editor_ops(expression_ui, expression_ui._ExprOp)
    wrong = [c.bl_idname for c in pose_ops + expr_ops if refused(c) == (c.bl_idname in c.BAKE_OK)]
    check("the Pose and Expression Editors refuse a baked character in every operator but those that only read",
          not wrong and len(pose_ops) > 20 and len(expr_ops) > 20
          and refused(pose_ui.MFB_OT_pose_edit) and refused(expression_ui.MFB_OT_expr_preview)
          and refused(expression_ui.MFB_OT_expr_game_lod_preview) and not refused(pose_ui.MFB_OT_pose_validate),
          wrong)
    reports = []
    me = type("Op", (), {"report": lambda self, kind, msg: reports.append(msg)})()
    scene.mfb_pose.armature = a
    r = pose_ui.MFB_OT_pose_update.execute(me, bpy.context)
    check("... and say why", r == {"CANCELLED"} and reports == [rig.baked_message(a)], (r, reports))
    scene.mfb_pose.armature = None

    class Me:                                       # an operator run, for execute and bake_ok
        def __init__(self, cls, **props):
            self.__dict__.update(props)
            self.cls = cls

        def report(self, kind, msg):
            reports.append(msg)

        def bake_ok(self, context):
            ok = self.cls.__dict__.get("bake_ok")
            return bool(ok and ok(self, context))

    a["mfb_head_dna"] = "stand-in"                  # what the Expression Editor needs to take the character
    scene.mfb_expr.armature = a
    meshes = len(bpy.data.meshes)
    reports.clear()
    X = expression_ui
    results_ = [X.MFB_OT_expr_previews.execute(Me(X.MFB_OT_expr_previews), bpy.context),
                X.MFB_OT_expr_bookmark.execute(Me(X.MFB_OT_expr_bookmark, action="APPLY"), bpy.context),
                X.MFB_OT_expr_game_lod_preview.execute(Me(X.MFB_OT_expr_game_lod_preview), bpy.context)]
    check("Preview Downstream, Apply Bookmark and the Game LOD preview refuse it, nothing made or switched",
          results_ == [{"CANCELLED"}] * 3 and len(reports) == 3 and len(bpy.data.meshes) == meshes
          and a.get(rig.PROP_DRIVE, "BOARD") == "BOARD", (results_, reports))
    ok = {act: X.MFB_OT_expr_bookmark.bake_ok(Me(X.MFB_OT_expr_bookmark, action=act), bpy.context)
          for act in ("ADD", "APPLY", "REMOVE", "PRESET_EYES", "PRESET_FULL")}
    check("bookmarks can be removed and the presets added, but not Add (the raw controls may not be the baked "
          "face) nor Apply", ok == {"ADD": False, "APPLY": False, "REMOVE": True, "PRESET_EYES": True,
                                    "PRESET_FULL": True}, ok)
    scene.mfb_expr.armature = None
    del a["mfb_head_dna"]

    removing = bake._remove_strip                   # the old bake can't all be removed, once the new is recorded
    calls = []

    def failing_remove(idb, track, strip):
        calls.append(strip.name)
        if len(calls) == 2:                         # the second old strip: the first is gone already
            raise RuntimeError("stand-in removal failure")
        return removing(idb, track, strip)

    bake._remove_strip = failing_remove
    try:
        r2 = run(bpy.ops.mfb.bake_rig, armature="A")
    finally:
        bake._remove_strip = removing
    left = [(idb.name, t.name) for idb in (a, HEADS["A"], HEADS["A"].data.shape_keys)
            for t in idb.animation_data.nla_tracks if t.name != bake.TRACK and t.name.startswith(bake.TRACK)]
    muted = [st.mute for idb in (a, HEADS["A"], HEADS["A"].data.shape_keys) for t in idb.animation_data.nla_tracks
             if t.name.endswith(" (old)") for st in t.strips]
    check("a bake whose old bake can't all be removed stands, recorded and shown, what is left of the old one muted",
          r2 == {"FINISHED"} and len(calls) == 2 and bake.baked(a) == (1, 10) and len(bake._bake_strips(a)) == 3
          and matches(outputs(a)) and len(left) == 2 and muted and all(muted), (r2, calls, left, muted))
    for idb in (a, HEADS["A"], HEADS["A"].data.shape_keys):    # the user deletes what is left
        for t in [t for t in idb.animation_data.nla_tracks if t.name != bake.TRACK and t.name.startswith(bake.TRACK)]:
            idb.animation_data.nla_tracks.remove(t)
    real_restore = bake.restore

    def failing_restore(arm, scene, saved, shown=None):
        if shown is not None:                       # putting the scene back once the new bake is written
            raise RuntimeError("stand-in restore failure")
        return real_restore(arm, scene, saved, shown)

    bake.restore = failing_restore
    try:
        r2 = run(bpy.ops.mfb.bake_rig, armature="A")
    finally:
        bake.restore = real_restore
    check("a bake written, the scene then not all put back, says so, not that nothing changed",
          "baked, but" in r2.get("ERROR", "") and "nothing changed" not in r2.get("ERROR", "")
          and bake.baked(a) == (1, 10) and len(bake._bake_strips(a)) == 3, r2)
    with rig.handlers_paused():
        scene.frame_set(4)

    def bake_tracks(*idbs):
        return [(idb.name, t.name, [st.mute for st in t.strips]) for idb in idbs if idb.animation_data
                for t in idb.animation_data.nla_tracks if t.name.startswith(bake.TRACK)]

    head_a, key_a = HEADS["A"], HEADS["A"].data.shape_keys
    calls.clear()
    bake._remove_strip = failing_remove
    try:
        r2 = run(bpy.ops.mfb.unbake_rig, armature="A")
    finally:
        bake._remove_strip = removing
    left = bake_tracks(a, head_a, key_a)
    check("an Un-bake that can't remove all the bake leaves the rig running and the rest muted",
          r2 == {"FINISHED"} and bake.baked(a) is None and matches(outputs(a)) and left
          and all(all(m) for _, _, m in left), (r2, left))
    for idb in (a, head_a, key_a):                  # the user deletes what is left
        for t in [t for t in idb.animation_data.nla_tracks if t.name.startswith(bake.TRACK)]:
            idb.animation_data.nla_tracks.remove(t)
    r2 = run(bpy.ops.mfb.bake_rig, armature="A")
    head_a.parent = None                            # a baked head mesh taken out of the character, then Un-bake
    r3 = run(bpy.ops.mfb.unbake_rig, armature="A")
    check("Un-bake removes the bake of a head mesh moved out of the character too",
          r2 == {"FINISHED"} and r3 == {"FINISHED"} and not bake_tracks(a, head_a, key_a), bake_tracks(a, head_a, key_a))
    head_a.parent = a

    r2 = run(bpy.ops.mfb.bake_rig, armature="A")
    copy = a.copy()                                 # a copy of the armature alone: its record still names A's head
    scene.collection.objects.link(copy)
    r3 = bake.remove(copy)                          # what Un-bake does to its bake (the stand-in rig has no copy)
    kept = bake_tracks(head_a, key_a)
    check("Un-bake of a copy of the armature leaves the original's head playing its bake",
          r2 == {"FINISHED"} and bake.baked(copy) is None and bake.baked(a) == (1, 10) and len(kept) == 2
          and not any(any(m) for _, _, m in kept) and len(bake._bake_strips(a)) == 3, (r3, kept))
    bpy.data.objects.remove(copy)

    class Stuck:                                    # a strip whose mute can't be set
        @property
        def mute(self):
            return False

        @mute.setter
        def mute(self, value):
            raise RuntimeError("stand-in mute failure")

    found = bake._bake_strips(a)
    real_strips = bake._bake_strips
    bake._bake_strips = lambda arm: [found[0], (found[1][0], found[1][1], Stuck())] + found[2:]
    try:
        r3 = run(bpy.ops.mfb.unbake_rig, armature="A")
    finally:
        bake._bake_strips = real_strips
    check("an Un-bake that can't mute the bake changes nothing and says it is still baked",
          "still baked" in r3.get("ERROR", "") and bake.baked(a) == (1, 10) and not found[0][2].mute,
          (r3, bake.baked(a), found[0][2].mute))

    class NoDelete:                                 # the armature, but its record can't be deleted
        def __init__(self, arm):
            object.__setattr__(self, "_arm", arm)

        def __getattr__(self, key):
            return getattr(self._arm, key)

        def __contains__(self, key):
            return key in self._arm

        def __getitem__(self, key):
            return self._arm[key]

        def get(self, key, default=None):
            return self._arm.get(key, default)

        def __delitem__(self, key):
            raise RuntimeError("stand-in record deletion failure")

    found = bake._bake_strips(a)
    bake._bake_strips = lambda arm: found
    try:
        bake.remove(NoDelete(a))
        err = None
    except RuntimeError as exc:
        err = str(exc)
    finally:
        bake._bake_strips = real_strips
    check("an Un-bake that can't drop the record leaves the bake playing, nothing muted",
          err and bake.baked(a) == (1, 10) and not any(st.mute for _, _, st in bake._bake_strips(a)), err)

    copy = a.copy()                                 # a copy of the armature alone, then the original un-baked
    scene.collection.objects.link(copy)
    shapes = next(st.action for idb, _, st in bake._bake_strips(a) if idb == key_a)
    repeat = key_a.animation_data.nla_tracks.new()  # the user plays the baked shapes again, on a track of theirs
    repeat.name = "Mine"
    repeat.strips.new("again", 20, shapes)
    r3 = run(bpy.ops.mfb.unbake_rig, armature="A")
    rec = next(r.to_dict() for r in copy[bake.PROP_BAKE]["strips"] if r["id"] == key_a)     # read before it goes
    repeat.name, repeat.strips[0].name = rec["track"], rec["strip"]     # ... named as the bake named its own
    try:
        bake.remove(copy)
        err = None
    except bake.Refused as exc:
        err = str(exc)
    check("Un-bake of a copy, the original un-baked first, leaves the original's head alone, a strip of the user's "
          "included", r3 == {"FINISHED"} and err is None and bake.baked(copy) is None
          and [t.name for t in key_a.animation_data.nla_tracks] == [rec["track"]], err)
    key_a.animation_data.nla_tracks.remove(repeat)
    bpy.data.objects.remove(copy)

    r2 = run(bpy.ops.mfb.bake_rig, armature="A")    # a linked copy of the character: the same shape keys
    copy, copy_head = a.copy(), head_a.copy()
    scene.collection.objects.link(copy)
    scene.collection.objects.link(copy_head)
    copy_head.parent = copy
    copy[bake.PROP_BAKE] = {**copy[bake.PROP_BAKE].to_dict(),
                            "strips": [{**r, "id": copy_head if r["id"] == head_a else r["id"]}
                                       for r in copy[bake.PROP_BAKE].to_dict()["strips"]]}
    for t in list(key_a.animation_data.nla_tracks):  # the user deletes the shared shape-key bake
        key_a.animation_data.nla_tracks.remove(t)
    errs = []
    for arm in (copy, a):
        try:
            bake.remove(arm)
        except bake.Refused as exc:
            errs.append(str(exc))
    check("with the shared shape-key bake deleted, both a linked copy and the original un-bake",
          r2 == {"FINISHED"} and not errs and bake.baked(a) is None and bake.baked(copy) is None, errs)
    bpy.data.objects.remove(copy_head)
    bpy.data.objects.remove(copy)
    del HEADS["A"]["wm_b"]                          # a wrinkle value the head doesn't have yet: the bake keys it
    head_a = HEADS["A"]
    head_a["wm_extra"] = 0.0                        # a wrinkle value of the user's, keyed, then edited by hand
    head_a.keyframe_insert('["wm_extra"]', frame=1)
    bpy.context.view_layer.update()                 # as the interface does after a change, before the next one
    with rig.handlers_paused():
        head_a["wm_extra"] = 0.7
        b.pose.bones["drv"].rotation_euler.x = 0.123     # B's keyed driver, edited by hand
    r = bpy.ops.mfb.bake_rig(armature="A")          # the whole range again, for the file
    check("a bake keeps a wrinkle value it made and keys", r == {"FINISHED"} and "wm_b" in HEADS["A"])
    check("... and the unkeyed edits of the user's own wrinkle value and of another character's keyed knob",
          close(head_a["wm_extra"], 0.7) and close(b.pose.bones["drv"].rotation_euler.x, 0.123),
          (head_a["wm_extra"], b.pose.bones["drv"].rotation_euler.x))
    path = out / "bake_keys_test.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    probe = out / "probe.py"
    probe.write_text(
        "import bpy, json, sys\n"
        "arm = bpy.data.objects['A']; head = bpy.data.objects['A_head']; kb = head.data.shape_keys.key_blocks\n"
        "rows = []\n"
        "for f in range(1, 11):\n"
        "    bpy.context.scene.frame_set(f); pbs = arm.pose.bones\n"
        "    rows.append({'drv': pbs['drv'].rotation_euler.x, 'out1.location': tuple(pbs['out1'].location),\n"
        "                 'out1.rotation_euler': tuple(pbs['out1'].rotation_euler), 'out2.scale': tuple(pbs['out2'].scale),\n"
        "                 'k1': kb['k1'].value, 'k2': kb['k2'].value, 'wm_a': head['wm_a'], 'wm_b': head['wm_b']})\n"
        "print('ROWS' + json.dumps({'rows': rows, 'addon': 'mfb' in __import__('sys').modules}))\n")
    run = subprocess.run([bpy.app.binary_path, "-b", "--factory-startup", str(path), "--python", str(probe)],
                         capture_output=True, text=True, timeout=300)
    line = next((ln for ln in run.stdout.splitlines() if ln.startswith("ROWS")), None)
    data = json.loads(line[4:]) if line else {"rows": [], "addon": True}
    check("the file, opened without the extension, plays the baked values on every frame",
          not data["addon"] and len(data["rows"]) == 10 and all(matches(o) for o in data["rows"]),
          run.stderr[-500:] if not line else "")
except Exception:
    traceback.print_exc()
    results.append(False)
finally:
    rig.update_rig, bake.targets = real               # the visible test runner keeps the modules for later suites

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if results and all(results) else 1)
