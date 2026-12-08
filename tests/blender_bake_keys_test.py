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


def fake_update_rig(arm, force=False):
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
    r = bpy.ops.mfb.bake_rig(armature="A")
    check("Bake on A finishes", r == {"FINISHED"})
    check("the frame and an unkeyed edit come back", scene.frame_current == 4
          and close(a.pose.bones["drv"].rotation_euler.y, 0.3), scene.frame_current)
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

    r = bpy.ops.mfb.unbake_rig(armature="B")
    unbaked_b = r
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
    check("the Face Rig panel offers Bake on both, Un-bake on the baked one",
          ops.count("mfb.bake_rig") == 2 and ops.count("mfb.unbake_rig") == 1
          and any("Baked frames 7-7" in t for t in labels), (ops, labels))

    del HEADS["A"]["wm_b"]                          # a wrinkle value the head doesn't have yet: the bake keys it
    r = bpy.ops.mfb.bake_rig(armature="A")          # the whole range again, for the file
    check("a bake keeps a wrinkle value it made and keys", r == {"FINISHED"} and "wm_b" in HEADS["A"])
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
