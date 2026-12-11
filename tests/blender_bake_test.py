"""Headless test of Bake Rig Animation on real rigs (needs Epic's ArchetypeDNA):
blender -b --factory-startup --python-exit-code 1 --python tests/blender_bake_test.py -- <ArchetypeDNA folder> <out>

A character with an animated face board (Face Board mode), animated raw attributes (Raw Attributes mode) and an
animated upper arm (body correctives) is baked; on sampled frames the keys, played with the rig held, give what
update_rig(force=True) writes there (bones, shape keys, wrinkle values). A new bake replaces only the baked actions, a
stopped one changes nothing, two characters bake on their own, and the saved file, opened by a Blender without the
extension, plays the baked frames (what the live rig writes, within 1e-5) and renders them as the live rig does. tests/blender_bake_keys_test.py checks the keys themselves with a
stand-in rig and no Epic data. A head DNA without blend shapes at LOD 0 (UE 5.8's SKM_Face.dna has none) gives no
shape keys to bake: shape keys are then checked by that test only. A folder whose head has some (a MetaHuman Creator
export, its head and body renamed SKM_Face.dna and SKM_Body.dna) checks them on real rigs too.
"""
import json
import subprocess
import sys
import tempfile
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
from mfb.blender.assemble import AssembleOptions, assemble, scan_folder  # noqa: E402
from mfb.dna.reader import read_dna  # noqa: E402

folder, out = sys.argv[sys.argv.index("--") + 1:][:2]
out = Path(out)
out.mkdir(parents=True, exist_ok=True)
TOL = 1e-5                      # keys hold float32 values: what the rig wrote, to rounding
FRAMES = (1, 4, 8)
results = []


def check(label, cond, detail=""):
    results.append(bool(cond))
    print(f"[{'PASS' if cond else 'FAIL'}] {label}{' - ' + str(detail) if detail else ''}")


def run(op, **kw):
    """An operator's result, or {"ERROR": message} when it reports an error (which raises from Python)."""
    try:
        return op(**kw)
    except RuntimeError as exc:
        return {"ERROR": str(exc)}


def character(scan, name):
    arm = assemble(AssembleOptions(head_dna=scan.head, body_dna=scan.body, name=name, materials=False))
    arm = arm["armatures"]["head"]
    head = next(o for o in arm.children if o.type == "MESH" and o.data.name.startswith("head_lod0_mesh"))
    head["mfb_wrinkles"] = True                     # set by the skin material; the rig writes wm_* on such meshes
    return arm


def animate(arm, sc):
    board = bpy.data.objects[arm[rig.PROP_BOARD_NAME]]
    unit = board["mfb_board_unit"]
    for bone, axis, values in (("CTRL_C_jaw", 1, (0, unit, 0.3 * unit)), ("CTRL_L_brow_raiseIn", 1, (0, 0, unit))):
        pb = board.pose.bones[bone]
        for f, v in zip((1, 5, 8), values):
            pb.location[axis] = v
            pb.keyframe_insert("location", index=axis, frame=f)
    arm_pb = arm.pose.bones["upperarm_l"]           # drives the body's RBF correctives
    prop = "rotation_quaternion" if arm_pb.rotation_mode == "QUATERNION" else "rotation_euler"
    for f, angle in ((1, 0.0), (8, 1.2)):
        if prop == "rotation_quaternion":
            arm_pb.rotation_quaternion = (np.cos(angle / 2), 0.0, 0.0, np.sin(angle / 2))
        else:
            arm_pb.rotation_euler = (0.0, 0.0, angle)
        arm_pb.keyframe_insert(prop, frame=f)
    sc.frame_set(1)
    return board


def sample(arm, what):
    b, k, m = bake.read(arm, what)
    return b, {key.name: v for key, v in k.items()}, {o.name: v for o, v in m.items()}


def diff(x, y) -> float:
    bx, kx, mx = x
    by, ky, my = y
    d = [float(np.abs(bx - by).max()) if bx.size else 0.0]
    d += [float(np.abs(kx[n] - ky[n]).max()) for n in kx if kx[n].size]
    d += [float(np.abs(mx[n] - my[n]).max()) for n in mx if mx[n].size]
    return max(d)


def baked_vs_live(arm, sc):
    """Per sampled frame: (keys played with the rig held, what update_rig writes), and the largest difference."""
    rig.update_rig(arm, force=True, baked_too=True)
    what = bake.targets(arm)
    worst, rows = 0.0, {}
    for f in FRAMES:
        with rig.handlers_paused():
            sc.frame_set(f)
            played = sample(arm, what)
            rig.update_rig(arm, force=True, baked_too=True)
            live = sample(arm, what)
        worst = max(worst, diff(played, live))
        rows[f] = played
    return worst, rows, what


def marked(owner):
    return sorted(a.name for a in bpy.data.actions if a.get(bake.PROP_BAKE) == owner)


def own_keys(obj):
    ad = obj.animation_data
    act = ad.action if ad else None
    if act is None:
        return []
    bags = [s.channelbag(ad.action_slot) for l in act.layers for s in l.strips] if hasattr(act, "layers") else [act]
    return sorted((fc.data_path, fc.array_index, len(fc.keyframe_points)) for bg in bags if bg for fc in bg.fcurves)


try:
    reset_scene()
    mfb.register()
    sc = bpy.context.scene
    sc.frame_start, sc.frame_end = 1, 8
    scan = scan_folder(folder)
    arm = character(scan, "BK")
    board = animate(arm, sc)
    board_keys, arm_keys = own_keys(board), own_keys(arm)

    r = run(bpy.ops.mfb.bake_rig, armature=arm.name)
    check("Face Board mode: Bake finishes", r == {"FINISHED"}, r)
    worst, rows, what = baked_vs_live(arm, sc)
    head_dna = read_dna(scan.head)              # the head meshes with blend shapes at LOD 0 (the character's LOD)
    targeted = {int(mi) for mi in head_dna.definition.lod_meshes.for_lod(0) if head_dna.meshes[int(mi)].blend_shapes}
    heads = {int(o["mfb_mesh_index"]): o for o in arm.children if o.type == "MESH" and o.get("mfb_role") == "head"}
    shaped = {heads[i].data.shape_keys for i in targeted if i in heads} - {None}
    check("the rigs ran: body and face bones, wrinkle values, and the shape keys of each head mesh with LOD 0 blend "
          "shapes, to bake" + ("" if targeted else " (this head DNA has none)"),
          len(what["bones"]) > 100 and bool(what["maps"]) and targeted <= set(heads) and len(shaped) == len(targeted)
          and set(what["keys"]) == shaped,
          f"{len(what['bones'])} bones, {len(what['keys'])} shape key sets for {len(targeted)} head meshes with "
          f"blend shapes, {len(what['maps'])} wrinkle meshes")
    played = [k for k in shaped if k.animation_data and any(
        s.action is not None and s.action.get(bake.PROP_BAKE) == arm for t in k.animation_data.nla_tracks for s in t.strips)]
    check("each of those shape key sets has an action of the bake on an NLA strip", len(played) == len(shaped),
          f"{len(played)} of {len(shaped)} sets")
    check(f"Face Board mode: on frames {FRAMES} the keys give what update_rig writes (within {TOL})", worst <= TOL,
          f"largest difference {worst:.2e}")
    moving = rows[1][0] - rows[8][0]
    check("the face moves over the range", float(np.abs(moving).max()) > 1e-3)
    body = sorted(rig.driven_bones(rig.cached_runtime(arm, "body")))   # from the body rig itself, not bake.targets

    def body_pose(f):
        with rig.handlers_paused():
            sc.frame_set(f)
            rig.update_rig(arm, force=True, baked_too=True)
        pbs = arm.pose.bones
        return np.array([[*pbs[i].location, *pbs[i].rotation_euler, *pbs[i].scale] for i in body], np.float32)

    live1, live8 = body_pose(1), body_pose(8)
    i = int(np.abs(live8 - live1).max(axis=1).argmax())
    row = what["bones"].index(body[i]) if body[i] in what["bones"] else None
    check("a body corrective moves with the animated upper arm, and its keys give what the rig writes",
          float(np.abs(live8 - live1)[i].max()) > 1e-3 and row is not None
          and float(np.abs(rows[1][0][row] - live1[i]).max()) <= TOL
          and float(np.abs(rows[8][0][row] - live8[i]).max()) <= TOL,
          f"{arm.pose.bones[body[i]].name}: moves {np.abs(live8 - live1)[i].max():.2e}, baked: {row is not None}")
    check("the board's and the armature's own actions are untouched", own_keys(board) == board_keys
          and own_keys(arm) == arm_keys)
    sc.frame_set(5)                                 # the handlers on: a knob moved by hand on the baked character
    held = sample(arm, what)
    jaw = board.pose.bones["CTRL_C_jaw"]
    jaw.location[1] = 0.0
    bpy.context.view_layer.update()
    check("a knob moved on the baked character doesn't move the face: the bake plays",
          diff(sample(arm, what), held) <= TOL, f"moved {diff(sample(arm, what), held):.2e}")
    curves = Path(tempfile.mkdtemp()) / "curves"    # a folder that doesn't exist: a refused export makes none
    r = run(bpy.ops.mfb.export_unreal, directory=str(curves), armature=arm.name, character=False, dna=False)
    check("exporting the face curves of the baked character is refused, nothing written",
          rig.baked_message(arm) in r.get("ERROR", "") and not curves.exists(), r)
    curves.parent.rmdir()
    sc.frame_set(5)
    first = marked(arm)

    r = run(bpy.ops.mfb.bake_rig, armature=arm.name)
    check("baking again replaces only the baked actions", r == {"FINISHED"} and marked(arm) == first
          and own_keys(board) == board_keys and own_keys(arm) == arm_keys, marked(arm))

    before = (marked(arm), sc.frame_current, [t.name for t in arm.animation_data.nla_tracks])
    job = bake.Bake(arm, sc, 1, 8)
    job.step(); job.step()
    job.cancel()
    check("a stopped bake changes nothing", (marked(arm), sc.frame_current,
                                             [t.name for t in arm.animation_data.nla_tracks]) == before)

    other = character(scan, "BK2")                  # a second character, baked on its own
    r = run(bpy.ops.mfb.bake_rig, armature=other.name)
    check("a second character bakes on its own", r == {"FINISHED"} and marked(arm) == first and marked(other)
          and not set(marked(other)) & set(first))
    other_board = bpy.data.objects[other[rig.PROP_BOARD_NAME]]
    other_board.pose.bones["CTRL_C_jaw"].location[1] = other_board["mfb_board_unit"]   # by hand, while baked
    bpy.context.view_layer.update()
    still = sample(other, bake.targets(other))
    r = run(bpy.ops.mfb.unbake_rig, armature=other.name)
    check("Un-bake removes the second character's bake only", r == {"FINISHED"} and not marked(other)
          and marked(arm) == first)
    check("... and its rig runs at once, from the knob moved while it was baked",
          diff(sample(other, bake.targets(other)), still) > 1e-3)

    sc.frame_set(1)                                 # an animated Face Rig LOD on the second character, not baked
    other[rig.PROP_LOD] = 0
    other.keyframe_insert(f'["{rig.PROP_LOD}"]', frame=1)
    other[rig.PROP_LOD] = 1
    other.keyframe_insert(f'["{rig.PROP_LOD}"]', frame=8)
    sc.frame_set(1)
    pb = other.pose.bones[min(rig.driven_bones(rig.cached_runtime(other, "head")))]
    with rig.handlers_paused():
        pb.location.x += 0.01                       # a driven bone edited by hand
    edited = tuple(pb.location)
    r = run(bpy.ops.mfb.bake_rig, armature=other.name)
    bpy.context.view_layer.update()                 # the first update after: the rig doesn't run again
    check("a bake over an animated Face Rig LOD is refused, and the rig keeps a hand edit after it",
          "LOD of BK2" in r.get("ERROR", "") and np.allclose(tuple(pb.location), edited, atol=1e-7),
          f"{r}, {tuple(pb.location)} vs {edited}")
    other.keyframe_delete(f'["{rig.PROP_LOD}"]', frame=1)
    other.keyframe_delete(f'["{rig.PROP_LOD}"]', frame=8)
    other[rig.PROP_LOD] = 0

    arm[rig.PROP_DRIVE] = "RAW"                     # Raw Attributes mode: the raw attributes animated
    root = arm.pose.bones[rig.FACE_ROOT]
    attr = next(a for a in rig.runtime(arm).raw_attrs if a.endswith("jawOpen"))
    for f, v in ((1, 0.0), (8, 1.0)):
        root[attr] = v
        root.keyframe_insert(f'["{attr}"]', frame=f, group=rig.FACE_ROOT)
    r = run(bpy.ops.mfb.bake_rig, armature=arm.name)
    worst, rows, _ = baked_vs_live(arm, sc)
    check("Raw Attributes mode: the keys give what update_rig writes", r == {"FINISHED"} and worst <= TOL,
          f"largest difference {worst:.2e}")

    head = next(iter(what["maps"]))
    with rig.handlers_paused():                     # what the live rig writes: the reference
        expect = {}
        for f in FRAMES:
            sc.frame_set(f)
            rig.update_rig(arm, force=True, baked_too=True)
            b, k, m = sample(arm, what)
            expect[f] = {"bones": b[:50].ravel().tolist(), "maps": m[head.name].tolist(),
                         "keys": {n: v[:200].tolist() for n, v in k.items()}}
        sc.frame_set(1)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))   # in front of the face (-Y is the front)
    sc.collection.objects.link(cam)
    sc.camera = cam
    face = arm.matrix_world @ arm.pose.bones[rig.FACE_ROOT].head
    unit = 1.0 if rig.assembled_in_metres(arm) else 100.0
    cam.location, cam.rotation_euler = (face.x, face.y - 0.6 * unit, face.z), (1.5708, 0, 0)
    cam.data.clip_end = 100 * unit
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 240, 240, 100
    sc.render.image_settings.file_format = "PNG"
    for name in ("render_ref_1.png", "render_ref_8.png", "render_0001.png", "render_0008.png"):
        (out / name).unlink(missing_ok=True)        # frames of an earlier run don't count

    def pixels(path):
        img = bpy.data.images.load(str(path))
        px = np.array(img.pixels[:], np.float32)
        bpy.data.images.remove(img)
        return px

    bake.remove(arm)                                # references from the live rig, no bake playing
    refs = {}
    for f in (1, 8):
        with rig.handlers_paused():
            sc.frame_set(f)
            rig.update_rig(arm, force=True, baked_too=True)
        sc.render.filepath = str(out / f"render_ref_{f}.png")
        bpy.ops.render.render(write_still=True)
        refs[f] = pixels(out / f"render_ref_{f}.png")
    r = run(bpy.ops.mfb.bake_rig, armature=arm.name)
    check("the live rig's frames 1 and 8 look different", r == {"FINISHED"}
          and float(np.abs(refs[1] - refs[8]).mean()) > 1e-3, f"mean difference {np.abs(refs[1] - refs[8]).mean():.4f}")
    sc.render.filepath = str(out / "render_")
    root[attr] = 0.0                                # the user's raw jaw key changed after the bake, not baked again:
    root.keyframe_insert(f'["{attr}"]', frame=8, group=rig.FACE_ROOT)   # the live rig would close the jaw
    path = out / "bake_test.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    probe = out / "bake_probe.py"
    probe.write_text(
        "import bpy, json, sys\n"
        f"arm = bpy.data.objects[{arm.name!r}]; head = bpy.data.objects[{head.name!r}]\n"
        f"bones = {[arm.pose.bones[i].name for i in what['bones'][:50]]!r}\n"
        f"maps = {what['maps'][head]!r}\n"
        f"keys = {{n: [kb.name for kb in k.key_blocks if kb != k.reference_key][:200] "
        f"for n, k in ((k.name, k) for k in bpy.data.shape_keys if k.name in {[k.name for k in what['keys']]!r})}}\n"
        "rows = {}\n"
        f"for f in {list(FRAMES)!r}:\n"
        "    bpy.context.scene.frame_set(f)\n"
        "    b = [v for n in bones for p in ('location', 'rotation_euler', 'scale') for v in getattr(arm.pose.bones[n], p)]\n"
        "    rows[f] = {'bones': b, 'maps': [head.get(a, 0.0) for a in maps],\n"
        "               'keys': {n: [bpy.data.shape_keys[n].key_blocks[kb].value for kb in names] for n, names in keys.items()}}\n"
        "print('ROWS' + json.dumps({'rows': rows, 'addon': 'mfb' in sys.modules}))\n")
    res = subprocess.run([bpy.app.binary_path, "-b", "--factory-startup", str(path), "--python", str(probe)],
                         capture_output=True, text=True, timeout=900)
    line = next((ln for ln in res.stdout.splitlines() if ln.startswith("ROWS")), None)
    data = json.loads(line[4:]) if line else {"rows": {}, "addon": True}
    worst = 0.0
    for f in FRAMES:
        got, want = data["rows"].get(str(f)), expect[f]
        if got is None:
            worst = float("inf")
            continue
        worst = max(worst, float(np.abs(np.float32(got["bones"]) - np.float32(want["bones"])).max()),
                    float(np.abs(np.float32(got["maps"]) - np.float32(want["maps"])).max()),
                    *(float(np.abs(np.float32(got["keys"][n]) - np.float32(v)).max()) for n, v in want["keys"].items()))
    check("opened without the extension, the file plays the baked frames", line and not data["addon"]
          and worst <= TOL, res.stderr[-400:] if not line else f"largest difference {worst:.2e}")
    res = subprocess.run([bpy.app.binary_path, "-b", "--factory-startup", str(path), "-s", "1", "-e", "8", "-j", "7",
                          "-a"], capture_output=True, text=True, timeout=900)
    got = {f: out / f"render_{f:04d}.png" for f in (1, 8)}
    worst = max((float(np.abs(pixels(got[f]) - refs[f]).mean()) if got[f].exists() else float("inf"))
                for f in (1, 8))
    check("and renders frames 1 and 8 as the live rig does (mean pixel difference within 1e-3)",
          res.returncode == 0 and worst <= 1e-3, f"mean difference {worst:.2e}" if worst < float("inf")
          else res.stderr[-400:])

    names = {"arm": arm.name, "head": head.name, "board": board.name,
             "bones": [arm.pose.bones[i].name for i in what["bones"][:50]], "maps": what["maps"][head],
             "keys": {k.name: [kb.name for kb in k.key_blocks if kb != k.reference_key][:200] for k in what["keys"]}}
    bpy.ops.wm.open_mainfile(filepath=str(path))    # opened again with the extension on: the rig leaves the bake
    sc = bpy.context.scene

    def frame_now():
        a, h = bpy.data.objects[names["arm"]], bpy.data.objects[names["head"]]
        b = [v for n in names["bones"] for p in ("location", "rotation_euler", "scale") for v in getattr(a.pose.bones[n], p)]
        return {"bones": b, "maps": [h.get(m, 0.0) for m in names["maps"]],
                "keys": {n: [bpy.data.shape_keys[n].key_blocks[kb].value for kb in kbs] for n, kbs in names["keys"].items()}}

    def gap(got, want):
        return max(float(np.abs(np.float32(got["bones"]) - np.float32(want["bones"])).max()),
                   float(np.abs(np.float32(got["maps"]) - np.float32(want["maps"])).max()) if want["maps"] else 0.0,
                   *(float(np.abs(np.float32(got["keys"][n]) - np.float32(v)).max()) for n, v in want["keys"].items()
                     if v))

    worst = gap(frame_now(), expect[sc.frame_current]) if sc.frame_current in expect else float("inf")
    for f in FRAMES:                                # as opened, then on each frame: the bake, not the changed key
        sc.frame_set(f)
        worst = max(worst, gap(frame_now(), expect[f]))
    reopened = bpy.data.objects[names["arm"]]
    raw = reopened.pose.bones[rig.FACE_ROOT]
    raw[attr] = 0.6                                 # the active input (Raw Attributes mode) moved by hand
    bpy.context.view_layer.update()
    worst = max(worst, gap(frame_now(), expect[FRAMES[-1]]))
    check("opened again with the extension on, the file plays the bake, an input moved by hand included",
          worst <= TOL and rig.baked(reopened) and reopened.get(rig.PROP_DRIVE) == "RAW",
          f"largest difference {worst:.2e}")
    r = run(bpy.ops.mfb.unbake_rig, armature=names["arm"])
    check("... and Un-bake runs the rig from that input", r == {"FINISHED"}
          and gap(frame_now(), expect[FRAMES[-1]]) > 1e-3, r)
except Exception:
    traceback.print_exc()
    results.append(False)

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if results and all(results) else 1)
