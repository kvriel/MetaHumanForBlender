"""Headless test of the Penetration Report (blender/penetration.py) on an assembled character.

blender -b --factory-startup --python tests/blender_penetration_test.py -- <ArchetypeDNA folder> <out folder>

Garments made from the body itself (duplicates of the body object, as Shift+D makes them), pushed along its
normals: 2 mm out is above the skin (but where the toes touch at rest), 2 mm in is under it, about 2 mm deep. The
neck seam between the head and the body is closed: a collar just inside it is under the skin, not ambiguous; with
the head moved 1 mm off the body, the seam opens and the collar is ambiguous. A sleeve bound with Bind to Body over
an elbow bent 120 degrees: the worst frame is a bent one and the worst vertex is at the elbow (shallow: the bound
sleeve follows the skin); the frame, the pose, and an unkeyed change to a keyed property of another object are
given back. The current frame is measured as it shows, subframe and unkeyed changes included. Also: the skin
hidden or disabled in the viewport, the colours and who owns them (a shared mesh and a reordering modifier get
none), faces crossing the skin with no vertex under it, a modifier that changes the vertex count, Export to Unreal
leaving the colours out, the refusals (no LOD 0 skin, two LOD 0 bodies, a skin with no faces), a character with
split skeletons (the head comes from the head rig) and one assembled in centimetres.
"""
import math
import os
import sys
from pathlib import Path

import bpy
import bmesh
import numpy as np
from mathutils import Euler, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _testutil import reset_scene  # noqa: E402
import mfb  # noqa: E402
from mfb.blender import bind, export_ue, rig  # noqa: E402
from mfb.blender import penetration as PB  # noqa: E402
from mfb.core import penetration as P  # noqa: E402
from mfb.blender.assemble import AssembleOptions, assemble, scan_folder  # noqa: E402

folder, out = sys.argv[sys.argv.index("--") + 1:][:2]
out = Path(out)
out.mkdir(parents=True, exist_ok=True)
fails = 0


def check(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"[{'PASS' if cond else 'FAIL'}] {label}{' - ' + detail if detail else ''}")


def build(name, **kw):
    global arm, body, head, scene
    res = assemble(AssembleOptions(head_dna=scan.head, body_dna=scan.body, name=name, blend_shapes=False,
                                   materials=False, **kw))
    arm = res["armatures"]["body"]
    body = bind.character_mesh(arm, "body")
    heads = [o for a in res["armatures"].values() for o in [bind.character_mesh(a, "head")] if o is not None]
    head = heads[0] if heads else None
    scene = bpy.context.scene
    return res


reset_scene()
mfb.register()
scan = scan_folder(folder)
arm = body = head = scene = None
build("P")
last_error = [""]


def run(objs, armature=None, **kw):
    """Run the report; the stored report is dropped first, so a report read after a failed run fails too."""
    last_error[0] = ""
    arm.pop(PB.PROP_REPORT, None)
    with bpy.context.temp_override(selected_objects=list(objs), active_object=objs[0] if objs else None):
        try:
            return bpy.ops.mfb.penetration_report(armature=arm.name if armature is None else armature, **kw)
        except RuntimeError as e:
            last_error[0] = str(e).strip().splitlines()[-1]
            print("   refused:", last_error[0])
            return {"CANCELLED"}


def report() -> dict:
    return {k: (v.to_list() if hasattr(v, "to_list") else v) for k, v in arm[PB.PROP_REPORT].items()}


def mesh_points(obj) -> np.ndarray:
    co = np.empty(len(obj.data.vertices) * 3)
    obj.data.vertices.foreach_get("co", co)
    return co.reshape(-1, 3)


def keep_only(obj, mask) -> None:
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not mask[v.index]], context="VERTS")
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def pushed(name: str, distance: float, keep=None, duplicate=True, source=None) -> bpy.types.Object:
    """A copy of the body pushed along its normals (out if distance > 0), with only the vertices `keep` says.
    duplicate: an object copy, as Shift+D makes it (the body's properties, parent, modifiers and groups); else a
    plain new object at the body's place."""
    src = source or body
    me = src.data.copy()
    me.name = name
    if duplicate:
        obj = src.copy()
        obj.data = me
        obj.name = name
        for c in src.users_collection:
            c.objects.link(obj)
    else:
        obj = bpy.data.objects.new(name, me)
        obj.matrix_world = src.matrix_world
        scene.collection.objects.link(obj)
    if me.shape_keys:
        obj.shape_key_clear()
    nrm = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("normal", nrm)
    me.vertices.foreach_set("co", mesh_points(obj).ravel() + distance * nrm)
    me.update()
    if keep is not None:
        keep_only(obj, keep(mesh_points(obj) @ np.array(src.matrix_world)[:3, :3].T
                            + np.array(src.matrix_world)[:3, 3]))
    return obj


def signed_of(obj, skins=None):
    """The per-vertex signed distances, as the report measures them now."""
    surface = PB.SkinSurface(bpy.context, skins or [body, head])
    co, *_ = PB.evaluated(bpy.context, obj)
    return (*surface.signed(co), co)


def bone_world(name: str) -> np.ndarray:
    bpy.context.view_layer.update()
    return np.array(arm.matrix_world @ arm.pose.bones[name].head)


# --- refusals
check("nothing selected is refused", run([]) == {"CANCELLED"} and "Select the garments" in last_error[0],
      last_error[0])
check("the body itself isn't a garment: it stays the skin", run([body]) == {"CANCELLED"}
      and "is the character's skin" in last_error[0], last_error[0])
outer = pushed("Out", 0.002)
check("an unknown rig is refused", run([outer], armature="Nope") == {"CANCELLED"} and "Nope" in last_error[0])
check("an end frame before the start is refused",
      run([outer], use_range=True, frame_start=5, frame_end=2) == {"CANCELLED"} and "before" in last_error[0])

# --- 2 mm out (a Shift+D duplicate of the body): above the skin, but where the toes touch each other at rest
check("a duplicate of the body is a garment", PB.PROP_REPORT not in arm and outer.get("mfb_role") == "body"
      and run([outer], colours=False) == {"FINISHED"}, last_error[0])
r = report()
s, amb, co = signed_of(outer)
under = P.under(s, amb)
check("2 mm out: the skin is the body and the head, the garment is not", r["skin"] == f"{body.name}, {head.name}",
      r["skin"])
check("2 mm out: the report counts the garment's vertices", r["vertices"] == len(outer.data.vertices),
      f"{r['vertices']}")
check("2 mm out: nothing under the skin above the feet (the toes touch at rest)",
      r["under"] == int(under.sum()) and r["under"] < 600 and (co[under, 2] < 0.05).all(),
      f"{r['under']} under, highest at z={co[under, 2].max() if under.any() else 0:.3f} m")
check("2 mm out: the median is +2 mm", abs(np.median(s) - 2.0) < 0.01, f"{np.median(s):.4f}")
check("2 mm out: the neck seam is closed, nothing ambiguous", r["ambiguous"] == 0, str(r["ambiguous"]))

# --- 2 mm in: under the skin
inner = pushed("In", -0.002)
run([inner], colours=False)
r = report()
s, amb, _ = signed_of(inner)
check("2 mm in: (almost) every vertex under the skin", r["under"] >= 0.99 * r["vertices"],
      f"{r['under']} of {r['vertices']}")
check("2 mm in: about 2 mm deep", abs(np.median(s) + 2.0) < 0.02, f"median {np.median(s):.4f}")
check("2 mm in: the deepest vertex and its depth are named", r["max_depth_mm"] >= 1.99 and r["worst_mesh"] == "In"
      and 0 <= r["worst_vertex"] < len(inner.data.vertices) and r["worst_frame"] == scene.frame_current,
      f"{r['max_depth_mm']:.3f} mm, {r['worst_mesh']} {r['worst_vertex']} frame {r['worst_frame']}")
bpy.data.objects.remove(outer)

# --- copies of the body on the rig: the assembler's record says which is the character's own
check("the assembler records the LOD 0 skin meshes on the rig", arm["mfb_skin"]["body"] == body
      and arm["mfb_skin"]["head"] == head)
twin = body.copy()
for c in body.users_collection:
    c.objects.link(twin)
check("an unselected copy of the body: the recorded body is still the skin", run([inner], colours=False)
      == {"FINISHED"} and report()["skin"].startswith(body.name + ","), last_error[0])
check("the original body selected, a copy not: the original is the skin, the copy isn't measured",
      run([body, inner], colours=False) == {"FINISHED"} and report()["skin"].startswith(body.name + ",")
      and report()["garments"] == "In", last_error[0])
record = arm["mfb_skin"].to_dict()
del arm["mfb_skin"]
check("a rig without the record (an earlier version) and two LOD 0 bodies: refused, by name",
      run([inner]) == {"CANCELLED"} and twin.name in last_error[0] and body.name in last_error[0], last_error[0])
bpy.data.objects.remove(twin)
arm["mfb_skin"] = record
sleeve_stub = pushed("Stub", 0.002, keep=lambda p: p[:, 2] > 1.2, duplicate=False)
lod_name = body.data.name
lod_coll = next(c for c in body.users_collection if "mfb_lod" in c)
body.data.name = "Skin"
lod_coll["mfb_lod"] = 2
check("the recorded body moved to LOD 2 (its collection, its mesh renamed): refused, never another in its place",
      run([inner]) == {"CANCELLED"} and "skin can't be found" in last_error[0] and body.name in last_error[0],
      last_error[0])
lod_coll["mfb_lod"] = 0
check("a renamed body mesh in the LOD 0 collection is the skin", run([inner], colours=False) == {"FINISHED"}
      and report()["skin"].startswith(body.name), last_error[0])
body.data.name = lod_name
offset = pushed("Offset", 0.003)                        # a Shift+D copy of the body, 3 mm out, on the rig
check("the offset copy is on the rig as a LOD 0 body mesh", offset.parent == arm
      and PB.mesh_lod(offset, "body") == 0 and offset.get(PB.PROP_ROLE) == "body")
body.parent = None                                      # the recorded body taken off the rig, the copy left on it
check("the recorded body taken off the rig, a copy of it on the rig: refused, naming the body",
      run([sleeve_stub]) == {"CANCELLED"} and "skin can't be found" in last_error[0] and body.name in last_error[0],
      last_error[0])
body.parent = arm
body.matrix_parent_inverse.identity()
bpy.context.view_layer.update()
check("back on the rig: the skin again", run([sleeve_stub], colours=False) == {"FINISHED"}
      and report()["skin"].startswith(body.name + ","), last_error[0])
bpy.data.objects.remove(offset)
bpy.data.objects.remove(sleeve_stub)

# --- the character's own head selected with a garment stays the skin, also beside an unselected copy of it
head_copy = head.copy()
for c in head.users_collection:
    c.objects.link(head_copy)
run([inner, head], colours=True)
r = report()
check("the original head selected with a garment, a copy of it not: the original is the skin",
      r["skin"] == f"{body.name}, {head.name}" and r["garments"] == "In" and P.PROP_COLOURS not in head.data,
      f"{r['skin']} / {r['garments']}")
bpy.data.objects.remove(head_copy)

# --- a mirrored character: inside stays inside
arm.scale.x = -1.0
bpy.context.view_layer.update()
ran = run([inner], colours=False)
r = report()
check("mirrored (scale x -1): 2 mm in is still under the skin", ran == {"FINISHED"}
      and r["under"] >= 0.99 * r["vertices"], f"{r['under']} of {r['vertices']}")
arm.scale.x = 1.0
bpy.context.view_layer.update()

# --- a skin with no faces is refused cleanly
empty = body.vertex_groups.new(name="none")
mask = body.modifiers.new("NoFaces", "MASK")
mask.vertex_group = "none"
head.hide_viewport = True
head_mask = head.modifiers.new("NoFaces", "MASK")
head_mask.vertex_group = head.vertex_groups.new(name="none").name
check("a skin that shows no faces is refused", run([inner]) == {"CANCELLED"} and "no faces" in last_error[0]
      and head.hide_viewport, last_error[0])
body.modifiers.remove(mask)
body.vertex_groups.remove(empty)
head.modifiers.remove(head_mask)
head.vertex_groups.remove(head.vertex_groups["none"])
head.hide_viewport = False
bpy.data.objects.remove(inner)

# --- the neck seam: closed while the head meets the body, open once it is moved off
quads = [p.vertices[:] for p in body.data.polygons]
tris = np.array([(q[0], q[k], q[k + 1]) for q in quads for k in range(1, len(q) - 1)])
rim = P.open_vertices(tris, len(body.data.vertices))
collar = pushed("Collar", -0.001, duplicate=False)
keep_only(collar, rim)
check("the collar is the body's neck rim", len(collar.data.vertices) == int(rim.sum()) > 50,
      str(len(collar.data.vertices)))
run([collar], colours=False)
r = report()
check("collar 1 mm inside the seam: under the skin, none ambiguous", r["under"] == r["vertices"]
      and r["ambiguous"] == 0, f"{r['under']} under, {r['ambiguous']} ambiguous of {r['vertices']}")
head.location.z += 0.001
bpy.context.view_layer.update()
run([collar], colours=False)
r = report()
check("the head moved 1 mm off the body: the collar is ambiguous, not under", r["ambiguous"] > r["vertices"] // 2
      and r["under"] + r["ambiguous"] <= r["vertices"], f"{r['under']} under, {r['ambiguous']} ambiguous")
head.location.z -= 0.001
bpy.context.view_layer.update()
bpy.data.objects.remove(collar)

# --- a sleeve bound to the body, the elbow bent 120 degrees over frames 1-10
elbow0 = bone_world("lowerarm_l")
shoulder = bone_world("upperarm_l")
hand = bone_world("hand_l")
wrist = hand - shoulder


def along_arm(p):
    """From the shoulder (0) to the wrist (1), with the points within 8 cm of that line: the arm, not the hand
    (folded onto the shoulder, it goes into the chest) nor the toes (which touch each other at rest)."""
    t = (p - shoulder) @ wrist / (wrist @ wrist)
    off = np.linalg.norm(p - shoulder - t[:, None] * wrist, axis=1)
    return (t > 0.1) & (t < 0.95) & (off < 0.08)


sleeve = pushed("Sleeve", 0.002, keep=along_arm, duplicate=False)
sleeve.vertex_groups.clear()
with bpy.context.temp_override(selected_objects=[sleeve], active_object=sleeve):
    bpy.ops.mfb.bind_to_body(armature=arm.name)
check("the sleeve is bound to the rig", sleeve.parent == arm)
pb = arm.pose.bones["lowerarm_l"]
pb.rotation_mode = "XYZ"
best = None
for axis in range(3):                                   # the elbow's bend: the axis and sign that fold the hand in
    for sign in (1, -1):
        e = Euler((0, 0, 0))
        e[axis] = sign * math.radians(120)
        pb.rotation_euler = e
        d = np.linalg.norm(bone_world("hand_l") - shoulder)
        if best is None or d < best[0]:
            best = (d, e.copy())
pb.rotation_euler = Euler((0, 0, 0))
pb.keyframe_insert("rotation_euler", frame=1)
pb.rotation_euler = best[1]
pb.keyframe_insert("rotation_euler", frame=10)
check("the bend folds the forearm in", best[0] < 0.6 * np.linalg.norm(wrist), f"{best[0]:.3f} m")
scene.frame_set(10)
elbow10 = bone_world("lowerarm_l")
# another object's keyed property, to be changed by hand without a key
dial = bpy.data.objects.new("Dial", None)
scene.collection.objects.link(dial)
dial["amount"] = 0.0
dial.keyframe_insert('["amount"]', frame=1)
dial["amount"] = 1.0
dial.keyframe_insert('["amount"]', frame=10)
dial["fit[mm]"] = 0.0                                   # a property name with brackets and a dot
dial.keyframe_insert('["fit[mm]"]', frame=1)
dial["fit[mm]"] = 4.0
dial.keyframe_insert('["fit[mm]"]', frame=10)
mat = bpy.data.materials.new("Cloth")                   # a socket of a material's own node tree
mat.use_nodes = True
bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
rough = bsdf.inputs["Roughness"]
rough.default_value = 0.0
rough.keyframe_insert("default_value", frame=1)
rough.default_value = 1.0
rough.keyframe_insert("default_value", frame=10)
sleeve.data.materials.append(mat)
body.hide_viewport = False                              # the body disabled in the viewport by a key from frame 6
body.keyframe_insert("hide_viewport", frame=1)
body.hide_viewport = True
body.keyframe_insert("hide_viewport", frame=6)
fb = bpy.data.objects[arm["mfb_board"]] if "mfb_board" in arm else None
jaw = fb.pose.bones["CTRL_C_jaw"] if fb is not None else None
check("the face board's jaw control is there", jaw is not None)
jaw.location.y = 0.0                                    # the jaw opens over frames 1-10: the face rig runs on each
jaw.keyframe_insert("location", index=1, frame=1)
jaw.location.y = -0.5
jaw.keyframe_insert("location", index=1, frame=10)
head.shape_key_add(name="Basis")
manual = head.shape_key_add(name="Manual")
head["mfb_wrinkles"] = True                             # as the skin material sets it: the face rig writes wm_*              # a shape key the face rig sets (to 0) when it runs
scene.frame_set(1)
run([sleeve], colours=False)
check("at rest (frame 1): no sleeve vertex under the skin", report()["under"] == 0, str(report()["under"]))
scene.frame_set(5)
tweak = Euler((0.1, 0.2, 0.3))
pb.rotation_euler = tweak                               # not keyed: a frame change alone would lose it
dial["amount"] = 0.77
dial["fit[mm]"] = 2.5
rough.default_value = 0.33
bpy.context.view_layer.update()
manual.value = 0.7                                      # by hand, after the face rig ran at frame 5
check("the face rig writes wrinkle values on the head (the jaw moved)", any(k.startswith("wm_") for k in head.keys()))
froot = rig._face_root(arm)                             # what the face rig adds when it runs: absent before
map_attr = rig.cached_runtime(arm).map_attrs[0]
if map_attr in froot:
    del froot[map_attr]
arm[rig.PROP_MAPS] = {"by_hand": 0.5}
for k in [k for k in head.keys() if k.startswith("wm_")]:
    del head[k]
head["wm_gone"] = 0.25
check("frame 5: the body is enabled in the viewport by its keys", not body.hide_viewport)
sleeve_co = mesh_points(sleeve).copy()
arm_basis = arm.matrix_basis.copy()
run([sleeve], use_range=True, frame_start=1, frame_end=10, colours=True, full_mm=5.0)
r = report()
check("over frames 1-10: vertices under the skin, in the bent frames", r["under"] > 0 and r["worst_frame"] >= 8
      and r["frames"] == "1-10", f"{r['under']} under, worst frame {r['worst_frame']}, {r['max_depth_mm']:.1f} mm")
dist = np.linalg.norm(np.array(r["worst_location"]) - elbow10)
check("the worst vertex is at the elbow", r["worst_mesh"] == "Sleeve" and dist < 0.12, f"{dist:.3f} m from it")
check("the frame is given back", scene.frame_current == 5 and scene.frame_subframe == 0.0, str(scene.frame_current))
check("an unkeyed change to a keyed bone is given back", np.allclose(tuple(pb.rotation_euler), tuple(tweak)),
      str(tuple(pb.rotation_euler)))
check("an unkeyed change to another object's keyed property is given back", abs(dial["amount"] - 0.77) < 1e-6,
      str(dial["amount"]))
check("... and to a keyed property named with brackets", abs(dial["fit[mm]"] - 2.5) < 1e-6, str(dial["fit[mm]"]))
check("... and to a keyed socket of a material's node tree", abs(rough.default_value - 0.33) < 1e-6,
      str(rough.default_value))
check("... and to a head shape key the face rig rewrites on each frame", abs(manual.value - 0.7) < 1e-6,
      str(manual.value))
bpy.context.view_layer.update()
check("... and it stays after the next update (the face rig finds its inputs unchanged)",
      abs(manual.value - 0.7) < 1e-6, str(manual.value))
check("... and the wrinkle values the face rig adds are absent again, its record of them given back",
      map_attr not in froot and arm[rig.PROP_MAPS].to_dict() == {"by_hand": 0.5}
      and [k for k in head.keys() if k.startswith("wm_")] == ["wm_gone"],
      f"{map_attr in froot} {arm[rig.PROP_MAPS].to_dict() if rig.PROP_MAPS in arm else None} "
      f"{[k for k in head.keys() if k.startswith('wm_')][:3]}")
here = scene.frame_current
run([sleeve], use_range=True, frame_start=1, frame_end=1, colours=False)
check("a range with no vertex under the skin stores no worst vertex or frame", report()["under"] == 0
      and not {"worst_mesh", "worst_vertex", "worst_frame", "worst_location"} & set(report()) and here != 1,
      str(sorted(report())))
check("the body, disabled by its keys from frame 6, was measured: the worst frame is a bent one",
      r["worst_frame"] >= 8 and not body.hide_viewport, f"frame {r['worst_frame']}")
body.animation_data_clear()
body.hide_viewport = False
check("the sleeve and the rig are unchanged", np.array_equal(mesh_points(sleeve), sleeve_co)
      and arm.matrix_basis == arm_basis and len(sleeve.modifiers) == 1)

# --- the current frame is measured as it shows: unkeyed changes, subframe, and nothing is reset
bent = best[1]                                          # the elbow fully bent at frame 5, not keyed
pb.rotation_euler = bent
bpy.context.view_layer.update()
s_now, amb_now, _ = signed_of(sleeve)
run([sleeve], colours=False)
now_under = report()["under"]
check("current frame: the pose as it shows (the unkeyed bend)", now_under > 0
      and now_under == int(P.under(s_now, amb_now).sum()) and np.allclose(tuple(pb.rotation_euler), tuple(bent)),
      str(now_under))
scene.frame_set(5, subframe=0.5)
pb.rotation_euler = bent
run([sleeve], colours=False)
check("current frame at a subframe: kept, and reported", scene.frame_subframe == 0.5
      and report()["frames"] == "5.5" and report()["under"] == now_under
      and np.allclose(tuple(pb.rotation_euler), tuple(bent)), f"{scene.frame_subframe} {report()['frames']}")
scene.frame_set(5)
pb.rotation_euler = bent
run([sleeve], use_range=True, frame_start=5, frame_end=5, colours=False)
ranged = report()["under"]
check("the unkeyed bend is given back after a range", np.allclose(tuple(pb.rotation_euler), tuple(bent)))
scene.frame_set(5)                                     # the keyed pose at frame 5
s_keyed, amb_keyed, _ = signed_of(sleeve)
check("a range starting at the current frame measures the keyed pose there, not the unkeyed bend",
      ranged == int(P.under(s_keyed, amb_keyed).sum()) and ranged < now_under,
      f"{ranged} keyed vs {now_under} bent")
pb.rotation_euler = tweak

# --- the colours: the depth at the worst frame, and only the report's own layer is touched
run([sleeve], use_range=True, frame_start=1, frame_end=10, colours=True, full_mm=5.0)
r = report()
attr = P.owned_colours(sleeve.data)
check("the sleeve is coloured, in a layer the report owns", attr is not None and attr.name == P.COLOUR_ATTR
      and sleeve.data.color_attributes.active_color == attr)
cols = np.zeros(len(attr.data) * 4, np.float32)
attr.data.foreach_get("color", cols)
cols = cols.reshape(-1, 4)
red = cols[:, 0] == 1.0                                  # under the skin: yellow to red
check("the worst vertex is the reddest", red[r["worst_vertex"]]
      and cols[r["worst_vertex"], 1] == cols[red, 1].min(), str(cols[r["worst_vertex"]]))
check("most of the sleeve is above the skin (blue-grey)",
      np.mean(np.all(np.isclose(cols[:, :3], (0.3, 0.4, 0.55), atol=1e-3), axis=1)) > 0.5)
worst = dict(r)

# --- the skin hidden, or disabled in the viewport, is measured the same and stays so
body.hide_set(True)
run([sleeve], use_range=True, frame_start=1, frame_end=10, colours=False)
check("the body hidden: the same result", abs(report()["max_depth_mm"] - worst["max_depth_mm"]) < 1e-6
      and body.hide_get())
body.hide_set(False)
body.hide_viewport = True
head.hide_viewport = True
run([sleeve], use_range=True, frame_start=1, frame_end=10, colours=False)
check("the skin disabled in the viewport: the same result, still disabled after",
      abs(report()["max_depth_mm"] - worst["max_depth_mm"]) < 1e-6 and body.hide_viewport and head.hide_viewport,
      f"{report()['max_depth_mm']:.3f} vs {worst['max_depth_mm']:.3f}")
body.hide_viewport = head.hide_viewport = False
check("colours off: the report's layer is removed", P.owned_colours(sleeve.data) is None
      and P.COLOUR_ATTR not in sleeve.data.color_attributes and P.PROP_COLOURS not in sleeve.data)
mine = sleeve.data.color_attributes.new(P.COLOUR_ATTR, "BYTE_COLOR", "CORNER")
run([sleeve], use_range=True, frame_start=1, frame_end=10, colours=True)
ours = P.owned_colours(sleeve.data)
check("a user's layer of that name is kept beside the report's", ours is not None and ours.name != P.COLOUR_ATTR
      and sleeve.data.color_attributes.get(P.COLOUR_ATTR) is not None
      and sleeve.data.color_attributes[P.COLOUR_ATTR].domain == "CORNER", ours and ours.name)
ours_name = ours.name if ours is not None else ""

# --- the report's layer survives editing the mesh: still its own, replaced by the next report, left out of export
def delete_vertex(obj, i):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[bm.verts[i]], context="VERTS")
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def add_vertex(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.new((0.0, 0.0, 3.0))
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


delete_vertex(sleeve, 0)
add_vertex(sleeve)                                      # a fresh vertex: its colour isn't the report's
attr = P.owned_colours(sleeve.data)
cols = np.zeros(len(attr.data) * 4, np.float32)
attr.data.foreach_get("color", cols)
cols[:4] = (0.11, 0.22, 0.33, 1.0)                      # one vertex painted over by hand
attr.data.foreach_set("color", cols)
still = P.owned_colours(sleeve.data)
check("vertices deleted, added and painted: the layer is still the report's", still is not None
      and still.name == attr.name, still and still.name)
sleeve.data.color_attributes.remove(attr)               # a layer of that name and kind made by hand: the report's
sleeve.data.color_attributes.new(P.COLOUR_ATTR if P.COLOUR_ATTR not in sleeve.data.color_attributes
                                 else ours_name, "FLOAT_COLOR", "POINT")
check("a point float layer under the recorded name is the report's, made by hand or not",
      P.owned_colours(sleeve.data) is not None)
delete_vertex(sleeve, len(sleeve.data.vertices) - 1)
run([sleeve], use_range=True, frame_start=1, frame_end=10, colours=True)
layers = [a.name for a in sleeve.data.color_attributes]
check("the next report replaces it: one report layer beside the user's", sorted(layers) == sorted(
      [P.COLOUR_ATTR, ours_name]) and P.owned_colours(sleeve.data) is not None, str(layers))
attr = P.owned_colours(sleeve.data)
cols = np.zeros(len(attr.data) * 4, np.float32)
attr.data.foreach_get("color", cols)
cols[:4] = (0.11, 0.22, 0.33, 1.0)
attr.data.foreach_set("color", cols)                    # painted over again, before the export
delete_vertex(sleeve, 0)

# --- Export to Unreal: the report's colours stay in Blender, the user's go
fbx = out / "penetration.fbx"
export_ue.export_character_fbx(fbx, arm, [o for o in arm.children if o.type == "MESH"])
check("the report's layer is still on the sleeve after the export", P.owned_colours(sleeve.data) is not None)
before = set(bpy.data.objects)
bpy.ops.import_scene.fbx(filepath=str(fbx))
imported = [o for o in set(bpy.data.objects) - before if o.type == "MESH" and o.name.startswith("Sleeve")]
names = [a.name for a in imported[0].data.color_attributes] if imported else []
check("the exported sleeve carries the user's colours only", len(imported) == 1 and len(names) == 1, str(names))
for o in set(bpy.data.objects) - before:
    bpy.data.objects.remove(o)

# --- a mesh shared by two objects at different places: measured each, coloured neither
scene.frame_set(1)
cuff = pushed("Cuff", -0.002, keep=along_arm, duplicate=False)
cuff2 = bpy.data.objects.new("Cuff2", cuff.data)
scene.collection.objects.link(cuff2)
cuff2.location.z += 0.5                                 # in the air
run([cuff, cuff2], colours=True)
r = report()
check("a shared mesh: both objects measured", r["vertices"] == 2 * len(cuff.data.vertices)
      and r["under"] >= 0.9 * len(cuff.data.vertices) and r["under"] <= len(cuff.data.vertices),
      f"{r['under']} under of {r['vertices']}")
check("a shared mesh: not coloured", P.PROP_COLOURS not in cuff.data and not len(cuff.data.color_attributes))
bpy.data.objects.remove(cuff2)

# --- a modifier that keeps the vertex count but may reorder: not coloured, not counted over a range
run([cuff], colours=True)
check("the cuff alone is coloured", P.owned_colours(cuff.data) is not None)
cuff.modifiers.new("Tri", "TRIANGULATE")
run([cuff], colours=False)
check("colours off after adding a modifier: the old layer is removed", P.PROP_COLOURS not in cuff.data
      and not len(cuff.data.color_attributes))
run([cuff], colours=True)
check("a garment with a modifier that may reorder its vertices: measured, not coloured",
      report()["vertices"] == len(cuff.data.vertices) and P.PROP_COLOURS not in cuff.data)
dial["amount"] = 0.55                                    # unkeyed, at frame 1
check("... and refused over a range", run([cuff], use_range=True, frame_start=1, frame_end=3) == {"CANCELLED"}
      and "reorder" in last_error[0], last_error[0])
check("a refused range gives back an unkeyed change too", abs(dial["amount"] - 0.55) < 1e-6
      and scene.frame_current == 1, str(dial["amount"]))
# an action played only by an NLA strip
nla = bpy.data.objects.new("NlaDial", None)
scene.collection.objects.link(nla)
nla["v"] = 0.0
nla.keyframe_insert('["v"]', frame=1)
nla["v"] = 1.0
nla.keyframe_insert('["v"]', frame=10)
act = nla.animation_data.action
nla.animation_data.action = None
track = nla.animation_data.nla_tracks.new()
track.strips.new("Play", 1, act)
scene.frame_set(1)
nla["v"] = 0.42
check("an unkeyed change to a property an NLA strip plays is kept by the snapshot", any(
      v[0] == nla and v[1] == '["v"]' and abs(v[3] - 0.42) < 1e-6 for v in PB.animated_values()))


class FakeStrip:
    def __init__(self, kind, action=None, strips=()):
        self.type, self.action, self.strips = kind, action, list(strips)


nested = [FakeStrip("CLIP", "a"), FakeStrip("META", strips=[FakeStrip("CLIP", "b"),
                                                             FakeStrip("META", strips=[FakeStrip("CLIP", "c")])])]
if "slots" in bpy.types.Action.bl_rna.properties:      # Blender 4.4 and later
    a1 = bpy.data.objects.new("SlotA", None)
    a2 = bpy.data.objects.new("SlotB", None)
    for o in (a1, a2):
        scene.collection.objects.link(o)
    a1.keyframe_insert("scale", frame=1)
    a1_action = a1.animation_data.action
    a2.animation_data_create()
    a2.animation_data.action = a1_action                    # one action, a second slot for SlotB
    a2.location.x = 0.0
    a2.keyframe_insert("location", index=0, frame=1)
    a2.location.x = 2.0
    a2.keyframe_insert("location", index=0, frame=10)
    scene.frame_set(1)
    a2.location.x = 0.6                                     # by hand
    slots_ok = len(a1_action.slots) == 2 and a2.animation_data.action_slot != a1.animation_data.action_slot
    check("an action with two slots: the second slot's keyed value is in the snapshot", slots_ok and any(
          v[0] == a2 and v[1] == "location" for v in PB.animated_values()), f"{len(a1_action.slots)} slots")

    class FakeBag:
        def __init__(self, curves):
            self.fcurves = curves

    class FakeSlotStrip:
        def __init__(self, bags):
            self.bags = bags

        def channelbag(self, slot):
            return self.bags.get(slot)

    class FakeLayer:
        def __init__(self, strips):
            self.strips = strips

    class FakeSlottedAction:                                  # Blender 4.4/4.5: fcurves is the first slot's
        def __init__(self):
            self.slots = ["s1", "s2"]
            self.fcurves = ["scale of s1"]
            bags = {"s1": FakeBag(["scale of s1"]), "s2": FakeBag(["location of s2"])}
            self.layers = [FakeLayer([FakeSlotStrip(bags)])]

    check("Blender 4.4/4.5 actions: the assigned slot's curves, not action.fcurves (the first slot's)",
          PB._fcurves(FakeSlottedAction(), "s2") == ["location of s2"]
          and PB._fcurves(FakeSlottedAction(), None) == [])
else:                                                   # before 4.4: the action's own F-curves
    legacy = bpy.data.objects.new("Legacy", None)
    scene.collection.objects.link(legacy)
    legacy.keyframe_insert("location", index=0, frame=1)
    check("an action without slots: its keyed value is in the snapshot", any(
          v[0] == legacy and v[1] == "location" for v in PB.animated_values()))
check("meta strips are walked into, at any depth", [st.action for st in PB._strips(nested) if st.action]
      == ["a", "b", "c"])
bpy.data.objects.remove(cuff)

# --- faces crossing the skin with no vertex under it
x = (shoulder[0] + elbow0[0]) / 2
y, z = elbow0[1], (shoulder[2] + elbow0[2]) / 2
me = bpy.data.meshes.new("Blade")
me.from_pydata([(x, y - 0.25, z - 0.25), (x, y + 0.25, z - 0.25), (x, y + 0.25, z + 0.25), (x, y - 0.25, z + 0.25)],
               [], [(0, 1, 2, 3)])
blade = bpy.data.objects.new("Blade", me)
scene.collection.objects.link(blade)
run([blade], colours=False)
r = stored = report()
check("a plane through the upper arm: no vertex under, one face crossing", r["under"] == 0
      and r.get("crossing_faces") == 1, f"{r['under']} under, {r.get('crossing_faces')} crossing")
run([blade], colours=False, crossing=False)
check("crossing faces not counted when turned off", "crossing_faces" not in report())

# --- a modifier that changes the vertex count
blade.modifiers.new("Sub", "SUBSURF").levels = 1
run([blade], colours=True)
check("a subdivided garment: measured as it shows, not coloured", report()["vertices"] == 9
      and P.owned_colours(blade.data) is None, str(report()["vertices"]))

# --- the garment outside the view layer is refused
coll = bpy.data.collections.new("Away")
scene.collection.children.link(coll)
coll.objects.link(blade)
scene.collection.objects.unlink(blade)
bpy.context.view_layer.layer_collection.children["Away"].exclude = True
check("a garment outside the view layer is refused", run([blade]) == {"CANCELLED"}
      and "view layer" in last_error[0], last_error[0])

# --- the frame range follows the rig chosen
other = bpy.data.objects.new("OtherRig", bpy.data.armatures.new("OtherRig"))
scene.collection.objects.link(other)
other.animation_data_create()
other.animation_data.action = bpy.data.actions.new("Other")
other["mfb_dummy"] = 0.0
other.keyframe_insert('["mfb_dummy"]', frame=20)
other.keyframe_insert('["mfb_dummy"]', frame=30)
probe = type("Props", (), {})()
probe.armature, probe.frame_start, probe.frame_end = other.name, 0, 0
PB._rig_changed(probe, bpy.context)
first = (probe.frame_start, probe.frame_end)
probe.armature = arm.name
PB._rig_changed(probe, bpy.context)
own_range = tuple(int(x) for x in arm.animation_data.action.frame_range)
check("choosing a rig sets the range to its action's", first == (20, 30)
      and (probe.frame_start, probe.frame_end) == own_range and own_range != first,
      f"{first} then {(probe.frame_start, probe.frame_end)}, its action {own_range}")

# --- stored on the armature
check("the report is stored on the armature", set(stored) >= {"rig", "skin", "garments", "frames", "vertices",
      "under", "ambiguous", "max_depth_mm"})

# --- another character in another scene, its face board linked into this one: a range scan here drives its face
# rig (the live rig updates every rig in the file); what that writes is given back too
q = assemble(AssembleOptions(head_dna=scan.head, body_dna=scan.body, name="Q", blend_shapes=False, materials=False))
q_arm = q["armatures"]["body"]
q_coll = next(c for c in scene.collection.children if q_arm.name in c.all_objects)
other = bpy.data.scenes.new("Other")
other.collection.children.link(q_coll)
scene.collection.children.unlink(q_coll)
q_board = bpy.data.objects[q_arm["mfb_board"]]
scene.collection.objects.link(q_board)
q_head = bind.character_mesh(q_arm, "head")
q_head["mfb_wrinkles"] = True
q_jaw = q_board.pose.bones["CTRL_C_jaw"]
q_jaw.location.y = 0.0
q_jaw.keyframe_insert("location", index=1, frame=1)
q_jaw.location.y = -0.5
q_jaw.keyframe_insert("location", index=1, frame=10)
scene.frame_set(1)
scene.frame_set(5)
check("the other character's face rig runs on this scene's frame changes", q_arm.name not in scene.objects
      and any(k.startswith("wm_") for k in q_head.keys()))
for k in [k for k in q_head.keys() if k.startswith("wm_")]:
    del q_head[k]
q_head["wm_gone"] = 0.25
q_arm[rig.PROP_MAPS] = {"by_hand": 0.5}
q_root = rig._face_root(q_arm)
q_attr = rig.cached_runtime(q_arm).map_attrs[0]
if q_attr in q_root:
    del q_root[q_attr]
q_bone = q_arm.pose.bones["FACIAL_C_Jaw"]               # a face joint its rig sets, moved by hand
q_bone.location = (0.001, 0.002, 0.003)
bpy.context.view_layer.update()
probe2 = pushed("Probe2", 0.002, keep=lambda p: p[:, 2] > 1.2, duplicate=False)
check("a range scan with another character's board in the scene", run([probe2], use_range=True, frame_start=1,
      frame_end=10, colours=False) == {"FINISHED"}, last_error[0])
check("... gives back that character's wrinkle values, its record of them and its face joints",
      [k for k in q_head.keys() if k.startswith("wm_")] == ["wm_gone"] and q_attr not in q_root
      and q_arm[rig.PROP_MAPS].to_dict() == {"by_hand": 0.5}
      and (q_bone.location - Vector((0.001, 0.002, 0.003))).length < 1e-9,
      f"{[k for k in q_head.keys() if k.startswith('wm_')][:3]} {q_attr in q_root} {tuple(q_bone.location)}")
bpy.context.view_layer.update()
check("... and they stay after the next update", [k for k in q_head.keys() if k.startswith("wm_")] == ["wm_gone"]
      and (q_bone.location - Vector((0.001, 0.002, 0.003))).length < 1e-9, str(tuple(q_bone.location)))

# --- split skeletons: the head mesh is on the head rig, which follows the body rig
mfb.unregister()
reset_scene()
mfb.register()
res = build("S", combine_skeletons=False, lods={0, 1})
check("split skeletons: the head is on its own rig", head is not None and head.parent != arm
      and bind.character_mesh(arm, "head") is None, head and head.parent and head.parent.name)
hat = pushed("Hat", -0.002, source=head, duplicate=False)
keep_only(hat, mesh_points(hat)[:, 2] > np.percentile(mesh_points(hat)[:, 2], 80))
run([hat], colours=False)
r = report()
check("split skeletons: the head is part of the skin, a garment inside it is under", r["skin"].endswith(head.name)
      and r["under"] >= 0.9 * r["vertices"], f"{r['skin']}: {r['under']} of {r['vertices']}")

# --- LOD 0 and LOD 1 built, no record, the LOD 0 body's mesh renamed: still the skin, by its collection
del arm["mfb_skin"]
body.data.name = "Skin"
check("LOD 0 and 1 built: the renamed LOD 0 body is the skin", run([hat], colours=False) == {"FINISHED"}
      and report()["skin"].startswith(body.name + ","), last_error[0])

# --- a character assembled in centimetres gives the same millimetres
mfb.unregister()
reset_scene()
mfb.register()
build("C", metres=False)
check("assembled in centimetres", abs(scene.unit_settings.scale_length - 0.01) < 1e-9)
inner = pushed("In", -0.2)                               # 2 mm in centimetres
run([inner], colours=False)
s, amb, _ = signed_of(inner)
check("centimetres: 2 mm in is about 2 mm deep, and (almost) every vertex is under",
      abs(np.median(s) + 2.0) < 0.02 and report()["under"] >= 0.99 * report()["vertices"],
      f"median {np.median(s):.4f}, {report()['under']} of {report()['vertices']}")
check("centimetres: the neck seam is closed", report()["ambiguous"] == 0, str(report()["ambiguous"]))

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush()
os._exit(1 if fails else 0)
