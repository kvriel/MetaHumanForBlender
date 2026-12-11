"""Headless test of Push Out (blender/pushout.py) on an assembled character.

blender -b --factory-startup --python-exit-code 1 --python tests/blender_pushout_test.py -- <ArchetypeDNA folder> <out>

Garments are made from the body's mesh (single-user, key-free copies with no character tags), 0.5 mm out along its
normals, a named group of vertices 2 mm in, and bound with Bind to Body. At the displayed rest pose the dent's
vertices end the gap above the skin, those beyond the falloff don't move, and the report finds nothing under the
skin; a protected vertex stays put (all of them protected: nothing moves, and the message says so); one undo gives
back two garments pushed together and the previous report; a character mesh selected with them is left alone; 1 km
from the origin, rounding refuses nothing and each seed's status is its new measurement. In centimetres, the rig
scaled unevenly and the garment's object turned, at an unkeyed bent pose: the seeds clear the skin by the gap; a
mirrored unbound garment too. Over a frame range, a sleeve over a bending elbow: a seed at its bent frame ends the
gap above the skin there, and a Penetration Report over the range agrees with what Push Out stored. At an unkeyed
pose on a subframe, the frame and the pose are given back, on success and on refusal. A collar inside the neck seam
is pushed out while the seam is closed, and left alone over a range where the seam opens. The refusals (another
modifier, one switched on by animation, Preserve Volume, two Armatures, B-Bone segments (also keyed on at the
displayed frame only), envelope multiply, shape keys, animated or driven positions or position attribute (by name or
as the active attribute), a shared mesh, a missing Protect group, a valid garment with a refused one, the head rig
of split skeletons, a driver reading the garment's geometry (also through the scene, by index, or an Active Scene
variable; its position attribute, the report's colours, an undeformed position, its texture space where it is
automatic at a sampled frame: keyed, or a sampled curve); a copy that shows elsewhere or whose Armature is off)
change nothing; a driver reading the garment's transform, a mesh custom property, a layer Push Out doesn't write, a
weight or a removed object, or a muted one, is fine; keyed Protect weights are read at each sampled frame, and other
keyed attributes are accepted; the candidates and the falloff are tried on copies, never on the garment (neighbours
put back there never move it); a setting of a modifier off on both is fine. What Blender makes follow the garment
(another object's Shrinkwrap, an object parented to a vertex, Geometry Nodes taking its geometry) follows the push,
the report stored being what a fresh one measures; the skin (its location, its visibility) or a bone of the rig
following such a follower is refused before anything changes, as Blender says it follows (a bone constrained at
another frame only, too), and were that not asked, once the garment is written, everything as it was on return; a
driver reading the bound box of an object that follows is refused, muted or reading that object's own mesh datablock
it is fine. A skin that follows the report's colours is caught once they're written; a skin that follows the report
(a driver, a speaker's, an Active Scene variable) is refused before anything changes, as Blender says it follows (a
bone constrained at another frame only to an object the report drives, too); were that not asked, once the report is
written, a skin that moves with it, a garment it moves at the frame shown or a modifier of the garment it switches
on, a Protect weight or B-Bone segments it changes, a flat garment it scales at the frame shown, are refused, a
material reading it is fine; a failure after the meshes are written (refreshing the colours, making or showing the
message) gives everything back; a crossing-only garment moves nothing; the report's colour layer is refreshed, a
user's isn't.
"""
import contextlib
import io
import math
import os
import sys
from pathlib import Path

import bpy
import bmesh
import numpy as np
from mathutils import Euler, Matrix

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _testutil import reset_scene  # noqa: E402
import mfb  # noqa: E402
from mfb.blender import bind  # noqa: E402
from mfb.blender import penetration as PB  # noqa: E402
from mfb.blender import pushout as PO  # noqa: E402
from mfb.core import penetration as P  # noqa: E402
from mfb.core import pushout as U  # noqa: E402
from mfb.blender.assemble import AssembleOptions, assemble, scan_folder  # noqa: E402
from mfb.blender.ctx import window_override  # noqa: E402

folder, out = sys.argv[sys.argv.index("--") + 1:][:2]
out = Path(out)
out.mkdir(parents=True, exist_ok=True)
fails = 0
GAP = 1.0
UNIT = 1.0                                              # scene units per metre (100 in centimetres)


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
last = {"error": "", "message": None, "garments": None}
_message = PO.MFB_OT_push_out._message


def spy(self, arm_, garments, *a):
    out_ = _message(self, arm_, garments, *a)
    last["message"], last["garments"] = out_, {g.name: g for g in garments}
    return out_


PO.MFB_OT_push_out._message = spy


def push(objs, armature=None, undo=False, **kw):
    """Run Push Out; undo: push an undo step, as a click in the interface does."""
    last.update(error="", message=None, garments=None)
    with bpy.context.temp_override(selected_objects=list(objs), active_object=objs[0] if objs else None):
        try:
            return bpy.ops.mfb.push_out("EXEC_DEFAULT", undo, armature=arm.name if armature is None else armature,
                                        **kw)
        except RuntimeError as e:
            last["error"] = str(e).strip().splitlines()[-1]
            print("   refused:", last["error"])
            return {"CANCELLED"}


def report_run(objs, **kw):
    arm.pop(PB.PROP_REPORT, None)
    with bpy.context.temp_override(selected_objects=list(objs), active_object=objs[0]):
        bpy.ops.mfb.penetration_report(armature=arm.name, **kw)
    return stored()


def stored() -> dict:
    return {k: (v.to_list() if hasattr(v, "to_list") else v) for k, v in arm[PB.PROP_REPORT].items()} \
        if PB.PROP_REPORT in arm else None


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


def skin_world(obj):
    """An object's evaluated points and unit vertex normals, in world space."""
    bpy.context.view_layer.update()
    ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = ev.to_mesh()
    n = len(me.vertices)
    co, nrm = np.empty(n * 3), np.empty(n * 3)
    me.vertices.foreach_get("co", co)
    me.vertices.foreach_get("normal", nrm)
    ev.to_mesh_clear()
    m = np.array(ev.matrix_world)
    nrm = nrm.reshape(-1, 3) @ np.linalg.inv(m[:3, :3])
    if np.linalg.det(m[:3, :3]) < 0:
        nrm = -nrm
    return co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3], nrm / np.linalg.norm(nrm, axis=1, keepdims=True)


def garment(name, keep, dent=None, out_m=0.0005, in_m=-0.002, matrix=None, source=None):
    """A garment from the body's mesh (a single-user copy, no shape keys, no vertex groups, no character tags), its
    vertices `out_m` out along the body's normals and those `dent` says `in_m`, only those `keep` says; its object
    at `matrix`. The dent's vertices go in a vertex group named Dent."""
    src = source or body
    pts, nrm = skin_world(src)
    me = src.data.copy()
    me.name = name
    obj = bpy.data.objects.new(name, me)
    scene.collection.objects.link(obj)
    if me.shape_keys:
        obj.shape_key_clear()
    obj.vertex_groups.clear()
    M = np.array(matrix if matrix is not None else Matrix.Identity(4))
    obj.matrix_world = Matrix(M.tolist())
    in_dent = dent(pts) if dent is not None else np.zeros(len(pts), bool)
    world = pts + np.where(in_dent, in_m, out_m)[:, None] * nrm
    Mi = np.linalg.inv(M)
    me.vertices.foreach_set("co", (world @ Mi[:3, :3].T + Mi[:3, 3]).ravel())
    me.update()
    kept = keep(pts)
    keep_only(obj, kept)
    sel = np.flatnonzero(in_dent[kept])
    if len(sel):
        obj.vertex_groups.new(name="Dent").add(sel.tolist(), 1.0, "REPLACE")
    return obj


def bind_to(objs):
    with bpy.context.temp_override(selected_objects=list(objs), active_object=objs[0]):
        bpy.ops.mfb.bind_to_body(armature=arm.name)


def clearance(obj, skins=None):
    """Signed mm of a garment's vertices, as they show now."""
    surface = PB.SkinSurface(bpy.context, skins or [body, head])
    co, *_ = PB.evaluated(bpy.context, obj)
    return surface.signed(co)


def rings_from(obj, seeds, n):
    """(V,) graph distance along the edges from the vertices `seeds`, capped at n + 1."""
    adj = U.adjacency(np.array([e.vertices[:] for e in obj.data.edges]), len(obj.data.vertices))
    dist = np.full(len(adj), n + 1)
    frontier = list(seeds)
    dist[frontier] = 0
    for k in range(1, n + 1):
        nxt = []
        for v in frontier:
            for u in adj[v]:
                if dist[u] > k:
                    dist[u] = k
                    nxt.append(u)
        frontier = nxt
    return dist


def bone_world(name: str) -> np.ndarray:
    bpy.context.view_layer.update()
    return np.array(arm.matrix_world @ arm.pose.bones[name].head)


def near(point, radius):
    return lambda p: np.linalg.norm(p - point, axis=1) < radius


rest_pts, _ = skin_world(body)


def middle(z0, z1):
    """A point of the body's skin, in the middle (x = 0), between heights z0 and z1: the one with the least y."""
    band = (np.abs(rest_pts[:, 0]) < 0.03) & (rest_pts[:, 2] > z0) & (rest_pts[:, 2] < z1)
    return rest_pts[band][np.argmin(rest_pts[band][:, 1])]


chest = middle(1.25, 1.35)
check("the chest is found", 1.25 < chest[2] < 1.35, str(chest.round(3)))

# --- refusals before anything: nothing selected, the skin itself, an unknown rig
check("nothing selected is refused", push([]) == {"CANCELLED"} and "Select the garments" in last["error"])
check("the body itself is the skin, not a garment", push([body]) == {"CANCELLED"}
      and "is the character's skin" in last["error"], last["error"])

# --- a dent in the chest, at the displayed rest pose
vest = garment("Vest", near(chest, 0.15), dent=near(chest, 0.025))
bind_to([vest])
check("the vest is bound to the rig", vest.parent == arm and [m.type for m in vest.modifiers] == ["ARMATURE"])
dent = np.flatnonzero([any(g.group == vest.vertex_groups["Dent"].index for g in v.groups)
                       for v in vest.data.vertices])
s0, a0 = clearance(vest)
under0 = P.under(s0, a0)
check("the dent is 2 mm under the skin, the rest 0.5 mm above", under0[dent].all() and under0.sum() == len(dent)
      and abs(np.median(s0[dent]) + 2.0) < 0.05, f"{under0.sum()} under of {len(s0)}, dent {len(dent)}")
co0 = mesh_points(vest)
belly = middle(0.95, 1.05)
belt = garment("Belt", near(belly, 0.1), dent=near(belly, 0.02))       # a second garment, pushed with the vest
bind_to([belt])
belt_co = mesh_points(belt).copy()
report_run([vest], colours=False)
before_report = stored()
bpy.ops.ed.undo_push(message="before Push Out")
ran = push([vest, belt], gap_mm=GAP, falloff=3, undo=True)
level, msg = last["message"] or ({""}, last["error"])
print("  ", msg)
s1, a1 = clearance(vest)
far = rings_from(vest, dent, 3) > 3
check("Push Out at the rest pose runs", ran == {"FINISHED"}, last["error"])
check("every seed is at least the gap above the skin, within 0.05 mm", (s1[dent] >= GAP - 0.05).all(),
      f"lowest {s1[dent].min():.3f} mm")
check("vertices more than 3 rings from every seed keep their coordinates", np.array_equal(mesh_points(vest)[far],
      co0[far]) and far.sum() > 100, f"{far.sum()} far")
check("the neighbours within 3 rings moved", (np.linalg.norm(mesh_points(vest)[~far] - co0[~far], axis=1) > 1e-6)
      .sum() > len(dent), f"{(~far).sum()} near")
r = stored()
check("the report on the armature is rebuilt: nothing under the skin", r is not None and r["under"] == 0
      and "worst_vertex" not in r and r["garments"] == "Vest, Belt", str(r))
check("the status bar says how many moved and the largest move", "Pushed out" in msg and "largest move" in msg
      and "None is under the skin now" in msg, msg)
g = last["garments"]["Vest"]
check("the largest move is the dent's: about 3 mm", 2.8 < float(msg.split("largest move ")[1].split(" mm")[0]) < 3.3,
      msg)
check("each seed cleared the gap", (g.status == U.CLEARED).all(), str(np.bincount(g.status, minlength=4)))
check("the belt moved too", not np.array_equal(mesh_points(belt), belt_co))

# --- one undo gives back the garment and the previous report
names = (arm.name, body.name, head.name)
with bpy.context.temp_override(**window_override()):
    bpy.ops.ed.undo()
vest, belt = bpy.data.objects["Vest"], bpy.data.objects["Belt"]
arm, body, head = (bpy.data.objects[n] for n in names)
scene = bpy.context.scene
check("one undo gives back both garments", np.array_equal(mesh_points(vest), co0)
      and np.array_equal(mesh_points(belt), belt_co))
check("... and the previous report", stored() == before_report, f"{stored()} vs {before_report}")

# --- a protected vertex never moves, neither as a seed nor as a neighbour
prot = vest.vertex_groups.new(name="Keep")
held = [int(dent[0]), int(np.flatnonzero(rings_from(vest, dent, 1) == 1)[0])]
prot.add(held, 0.5, "REPLACE")
push([vest], gap_mm=GAP, falloff=3, protect="Keep")
moved = np.linalg.norm(mesh_points(vest) - co0, axis=1) > 0
check("protected: a seed and a neighbour in the Keep group stay put, the others move", not moved[held].any()
      and moved[dent[1:]].all(), last["error"] or str(moved[held]))
level, msg = last["message"]
check("... the protected seed is reported still under", "1 still under the skin" in msg and "1 protected" in msg,
      msg)
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
prot.add(dent.tolist(), 1.0, "REPLACE")
push([vest], gap_mm=GAP, falloff=3, protect="Keep")
level, msg = last["message"]
check("every vertex under the skin protected: nothing moves, and the message says why",
      np.array_equal(mesh_points(vest), co0) and msg.startswith(f"{len(dent)} garment vertices go under the skin")
      and "nothing pushed" in msg and "No garment vertex" not in msg, msg)
vest.vertex_groups.remove(prot)

# --- a mesh of the character selected with a garment is left alone, the garment pushed
lod1 = next((o for o in arm.children if o.type == "MESH" and bind._is_character_mesh(o) and o not in (body, head)),
            None)
lod1_co = mesh_points(lod1).copy()
push([vest, lod1], gap_mm=GAP)
level, msg = last["message"] or ("", last["error"])
check(f"a character mesh ({lod1.name}) selected with a garment: left alone, the garment pushed",
      np.array_equal(mesh_points(lod1), lod1_co) and not np.array_equal(mesh_points(vest), co0)
      and "is a mesh of a character, left alone" in msg, msg)
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()

# --- a failure while making the final message: everything given back
report_run([vest], colours=True)
rep, cols = stored(), np.empty(len(vest.data.vertices) * 4, np.float32)
P.owned_colours(vest.data).data.foreach_get("color", cols)


def broken(*a):
    raise RuntimeError("message broke")


PO.MFB_OT_push_out._message = broken
with contextlib.redirect_stderr(io.StringIO()):
    ran = push([vest], gap_mm=GAP)
PO.MFB_OT_push_out._message = spy
now_cols = np.empty_like(cols)
P.owned_colours(vest.data).data.foreach_get("color", now_cols)
check("a failure making the status message: the garment, the report and its colours are given back",
      ran == {"CANCELLED"} and np.array_equal(mesh_points(vest), co0) and stored() == rep
      and np.array_equal(now_cols, cols), last["error"])
PO.MFB_OT_push_out._message = lambda *a: ({"NOT_A_LEVEL"}, "bad level")
with contextlib.redirect_stderr(io.StringIO()):
    ran = push([vest], gap_mm=GAP)
PO.MFB_OT_push_out._message = spy
P.owned_colours(vest.data).data.foreach_get("color", now_cols)
check("a failure showing the status message: everything given back too", ran == {"CANCELLED"}
      and np.array_equal(mesh_points(vest), co0) and stored() == rep and np.array_equal(now_cols, cols),
      last["error"])
report_run([vest], colours=False)

# --- far from the origin (the character 1 km off): rounding doesn't refuse it, and what is said is what is measured
arm.location.x += 1000.0
bpy.context.view_layer.update()
ran = push([vest], gap_mm=GAP)
g = last["garments"]["Vest"] if last["garments"] else None
s, a = clearance(vest)
if g is not None:
    measured = np.where(s[g.seed_ids] >= GAP - U.TOL_MM, U.CLEARED, np.where(s[g.seed_ids] >= -P.UNDER_MM, U.SHORT,
                                                                             U.UNDER))
    measured[~g.moved[g.seed_ids]] = U.SKIPPED
check("1 km from the origin: pushed out, not refused for float rounding", ran == {"FINISHED"}, last["error"])
check("... no vertex newly under the skin, and each seed's status is its new measurement",
      g is not None and not (P.under(s, a) & ~g.under_before).any() and np.array_equal(measured, g.status),
      str(np.bincount(g.status, minlength=4)) if g is not None else "")
check("... and every seed that moved is better than where it started", g is not None
      and (s[g.seed_ids][g.moved[g.seed_ids]] > g.seed_start[g.moved[g.seed_ids]]).all())
arm.location.x -= 1000.0
bpy.context.view_layer.update()
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
check("a rig scaled down uniformly is invertible; a flat one isn't", PO._invertible(np.diag([5e-5] * 3 + [1.0]))
      and not PO._invertible(np.diag([1.0, 1.0, 0.0, 1.0])))

# --- refusals, nothing changed
refusals = []


def refused(label, objs, want, **kw):
    pts = [mesh_points(o).copy() for o in objs]
    rep = stored()
    ran_ = push(objs, gap_mm=GAP, **kw)
    same = all(np.array_equal(mesh_points(o), p) for o, p in zip(objs, pts)) and stored() == rep
    check(f"refused, nothing changed: {label}", ran_ == {"CANCELLED"} and want in last["error"] and same,
          last["error"])


sub = vest.modifiers.new("Sub", "SUBSURF")
refused("Subdivision after the Armature", [vest], "Sub (Subsurf)")
sub.show_viewport = False
check("a modifier off in the viewport is ignored", push([vest], gap_mm=GAP) == {"FINISHED"}, last["error"])
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
sub.keyframe_insert("show_viewport", frame=1)
sub.show_viewport = True
sub.keyframe_insert("show_viewport", frame=3)
sub.show_viewport = False
scene.frame_set(1)
refused("a modifier switched on by animation within the range", [vest], "at frame 3", use_range=True,
        frame_start=1, frame_end=3)
check("... and the frame is given back", scene.frame_current == 1 and not sub.show_viewport)
vest.animation_data_clear()
vest.modifiers.remove(sub)
mod = vest.modifiers[0]
mod.use_deform_preserve_volume = True
refused("Preserve Volume", [vest], "Preserve Volume")
mod.use_deform_preserve_volume = False
second = vest.modifiers.new("Armature.001", "ARMATURE")
second.object = arm
refused("two Armatures", [vest], "Armature.001")
vest.modifiers.remove(second)
spine = next(n for n in ("spine_05", "spine_04", "spine_03") if n in vest.vertex_groups)
bone = arm.data.bones[spine]
bone.bbone_segments = 4
refused("a deforming bone with B-Bone segments", [vest], spine)
bone.bbone_segments = 1
bone.keyframe_insert("bbone_segments", frame=1)
bone.bbone_segments = 4
bone.keyframe_insert("bbone_segments", frame=5)
scene.frame_set(5)
refused("B-Bone segments at the displayed frame, outside the range", [vest], spine, use_range=True, frame_start=1,
        frame_end=1)
check("... the displayed frame is given back", scene.frame_current == 5)
arm.data.animation_data_clear()
bone.bbone_segments = 1
scene.frame_set(1)
bone.use_envelope_multiply = True
refused("a deforming bone with envelope multiply", [vest], spine)
bone.use_envelope_multiply = False
vest.shape_key_add(name="Basis")
refused("shape keys", [vest], "shape keys")
vest.shape_key_clear()
vest.data.vertices[0].keyframe_insert("co", frame=1)
refused("an animated vertex position", [vest], "animated or driven")
vest.data.animation_data_clear()
vest.data.keyframe_insert('attributes["position"].data[0].vector', frame=1)
refused("an animated position attribute", [vest], "animated or driven")
vest.data.animation_data_clear()
vest.data.driver_add('attributes["position"].data[0].vector', 2)
bpy.context.view_layer.update()
driven, rep = mesh_points(vest).copy(), stored()           # the driver itself moves vertex 0
check("refused, nothing changed: a driven position attribute", push([vest], gap_mm=GAP) == {"CANCELLED"}
      and "animated or driven" in last["error"] and np.array_equal(mesh_points(vest), driven) and stored() == rep,
      last["error"])
vest.data.animation_data_clear()
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
vest.data.attributes.active = vest.data.attributes["position"]
vest.data.keyframe_insert("attributes.active.data[0].vector", frame=1)
refused("an animated position attribute, as the active attribute", [vest], "animated or driven")
vest.data.animation_data_clear()

# --- animated weights are read at each frame: a vertex protected at one sampled frame never moves
keep = vest.vertex_groups.new(name="Keep")
held = int(dent[0])
keep.add([held], 0.0, "REPLACE")
slot = next(i for i, ge in enumerate(vest.data.vertices[held].groups) if ge.group == keep.index)
w = vest.data.vertices[held].groups[slot]
w.weight = 0.0
w.keyframe_insert("weight", frame=1)
w.weight = 1.0
w.keyframe_insert("weight", frame=2)
scene.frame_set(1)
ran = push([vest], gap_mm=GAP, protect="Keep", use_range=True, frame_start=1, frame_end=2)
moved = np.linalg.norm(mesh_points(vest) - co0, axis=1) > 0
check("a Protect weight keyed from 0 (frame 1) to 1 (frame 2): over frames 1-2 that vertex never moves",
      ran == {"FINISHED"} and not moved[held] and moved[dent[1:]].all(), last["error"])
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
ran = push([vest], gap_mm=GAP, protect="Keep")
check("... and with Frame Range off (weight 0 at frame 1): keyed weights aren't refused, the vertex moves",
      ran == {"FINISHED"} and np.linalg.norm(mesh_points(vest)[held] - co0[held]) > 0.002, last["error"])
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
scene.frame_set(2)
ran = push([vest], gap_mm=GAP, protect="Keep", use_range=True, frame_start=1, frame_end=1)
check("... and over frames 1-1 shown at frame 2 (weight 1 there): the weight at frame 1 counts, the vertex moves",
      ran == {"FINISHED"} and np.linalg.norm(mesh_points(vest)[held] - co0[held]) > 0.002, last["error"])
scene.frame_set(1)
vest.data.animation_data_clear()
vest.vertex_groups.remove(keep)
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()

# --- an animated attribute that isn't the positions is left alone: pushed, its animation kept
heat = vest.data.attributes.new("heat", "FLOAT", "POINT")
vest.data.keyframe_insert('attributes["heat"].data[0].value', frame=1)
ran = push([vest], gap_mm=GAP)
paths = [fc.data_path for fc in PB._fcurves(vest.data.animation_data.action,
                                            getattr(vest.data.animation_data, "action_slot", None))]
check("a keyed attribute other than the positions: pushed out, its animation kept", ran == {"FINISHED"}
      and paths == ['attributes["heat"].data[0].value'], last["error"] or str(paths))
vest.data.animation_data_clear()
vest.data.attributes.remove(vest.data.attributes["heat"])
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
odd = vest.data.attributes.new("heat.data[0]", "FLOAT", "POINT")
vest.data.keyframe_insert('attributes["heat.data[0]"].data[0].value', frame=1)
vest.data.attributes.remove(odd)                                 # its F-curve stays, pointing at nothing
check("a keyed attribute named heat.data[0], then removed (its F-curve left): not positions", push(
      [vest], gap_mm=GAP) == {"FINISHED"}, last["error"])
vest.data.animation_data_clear()
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
tint = vest.data.color_attributes.new("Tint", "FLOAT_COLOR", "POINT")
vest.data.attributes.active_color = tint
vest.data.keyframe_insert("attributes.active_color.data[0].color", frame=1)
check("a keyed colour through the active colour attribute: not positions, pushed out", push(
      [vest], gap_mm=GAP) == {"FINISHED"}, last["error"])
vest.data.animation_data_clear()
vest.data.color_attributes.remove(vest.data.color_attributes["Tint"])
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()

# --- a driver that reads the garment's geometry is refused up front: nothing changes
report_run([vest], colours=False)
rep = stored()


def driven_by_dent(owner, path, expression, index=-1):
    """A driver on owner's `path` (element `index`) that reads the first dent vertex's Z; `expression` in var, z0."""
    fc = owner.driver_add(path, index)
    v = fc.driver.variables.new()
    v.targets[0].id_type = "MESH"
    v.targets[0].id = vest.data
    v.targets[0].data_path = f"vertices[{int(dent[0])}].co[2]"
    fc.driver.expression = expression.replace("z0", repr(float(co0[int(dent[0]), 2])))
    bpy.context.view_layer.update()


def refused_reader(label, words):
    ran = push([vest], gap_mm=GAP)
    check(f"read by {label}: refused naming it, the garment and report as they were", ran == {"CANCELLED"}
          and "are read by" in last["error"] and all(w in last["error"] for w in words)
          and np.array_equal(mesh_points(vest), co0) and stored() == rep, last["error"])


smooth = vest.modifiers.new("Smooth", "SMOOTH")
smooth.show_viewport = False
driven_by_dent(vest, 'modifiers["Smooth"].show_viewport', "abs(var - z0) > 0.0001")
refused_reader("a driver on its own modifier (Smooth switched on as a vertex moves)", ["Smooth"])
vest.driver_remove('modifiers["Smooth"].show_viewport')
vest.modifiers.remove(smooth)
x0 = body.location.x
driven_by_dent(body, "location", f"{body.location.x!r} + var - z0", 0)
refused_reader("a driver on the skin's location", [body.name, "location"])
body.driver_remove("location", 0)
body.location.x = x0
# --- what Blender makes follow the garment's vertices follows the push, as it follows any edit of the mesh: nothing
# is refused for it, and the report stored is what a fresh one measures


def followed(label, where):
    """Push the vest with a follower in place (`where()`: what the follower shows now): Push Out finishes, the
    follower shows elsewhere, the report stored is what a fresh Penetration Report measures, and the follower comes
    back with the vest's vertices. Returns the report to go on from."""
    bpy.context.view_layer.update()
    before = where()
    ran = push([vest], gap_mm=GAP)
    bpy.context.view_layer.update()
    after, pushed = where(), stored()
    fresh = report_run([vest], colours=False)
    vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
    vest.data.update()
    bpy.context.view_layer.update()
    moved = float(np.abs(after - before).max()) * 1000 if after.shape == before.shape else -1.0
    check(f"{label}: pushed out, it follows, the report is what a fresh one measures, and it comes back with the vest",
          ran == {"FINISHED"} and moved > 0.1 and pushed == fresh and pushed["under"] == 0
          and np.array_equal(where(), before), last["error"] or f"moved {moved:.3f} mm, {pushed}")
    return report_run([vest], colours=False)


tri = bpy.data.meshes.new("Reader")                      # a triangle 1 cm in front of the dent
tri.from_pydata([tuple(q) for q in PB.evaluated(bpy.context, vest)[0][dent[:3]] + (0.0, -0.01, 0.0)], [], [(0, 1, 2)])
other = bpy.data.objects.new("Reader", tri)
scene.collection.objects.link(other)
wrap = other.modifiers.new("Wrap", "SHRINKWRAP")
wrap.target = vest
rep = followed("another object's Shrinkwrap on the garment", lambda: PB.evaluated(bpy.context, other)[0])
other.modifiers.remove(wrap)
other.parent, other.parent_type = vest, "VERTEX"
other.parent_vertices[0] = int(dent[0])
rep = followed("an object parented to one of its vertices", lambda: np.array(
    other.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.translation))
other.parent_type = "OBJECT"
other.parent = None
tree = bpy.data.node_groups.new("Takes", "GeometryNodeTree")
tree.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
info, group_out = tree.nodes.new("GeometryNodeObjectInfo"), tree.nodes.new("NodeGroupOutput")
info.inputs["Object"].default_value = vest
info.transform_space = "RELATIVE"
tree.links.new(info.outputs["Geometry"], group_out.inputs[0])
gn = other.modifiers.new("Nodes", "NODES")
gn.node_group = tree
rep = followed("another object's Geometry Nodes taking its geometry", lambda: PB.evaluated(bpy.context, other)[0])
other.modifiers.remove(gn)
bpy.data.node_groups.remove(tree)
vest.data["stiffness"] = 1.0
fc = other.driver_add("location", 1)
v = fc.driver.variables.new()
v.targets[0].id_type = "SCENE"
v.targets[0].id = scene
v.targets[0].data_path = f'objects["{vest.name}"].data["stiffness"]'
fc.driver.expression = "var"
check("a driver reading the garment's mesh custom property through the scene: pushed out",
      push([vest], gap_mm=GAP) == {"FINISHED"}, last["error"])
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
report_run([vest], colours=False)
rep = stored()
v.targets[0].data_path = f"objects[{list(scene.objects).index(vest)}].data.vertices[0].co[2]"
refused_reader("a driver reading a vertex through the scene, by index", [other.name, "location"])
report_run([vest], colours=True)                         # the report's colour layer, which Push Out refreshes
rep = stored()
v.targets[0].data_path = (f"objects[{list(scene.objects).index(vest)}].data.color_attributes"
                          f'["{P.owned_colours(vest.data).name}"].data[0].color[0]')
refused_reader("a driver reading the report's colours on the garment through the scene, by index",
               [other.name, "location"])
heat = vest.data.attributes.new("heat", "FLOAT", "POINT")
v.targets[0].data_path = f'objects["{vest.name}"].data.attributes["heat"].data[0].value'
check("a driver reading a layer of the garment Push Out doesn't write (a float attribute): pushed out",
      push([vest], gap_mm=GAP) == {"FINISHED"}, last["error"])
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
v.targets[0].data_path = f'objects["{vest.name}"].data.vertices[0].groups[0].weight'
check("... or a vertex weight: pushed out", push([vest], gap_mm=GAP) == {"FINISHED"}, last["error"])
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
heat.name = 'heat "C"'
v.targets[0].data_path = f'objects["{vest.name}"].data.attributes["heat \\"C\\""].data[0].value'
check("... named with quotes (escaped in the path): pushed out", push([vest], gap_mm=GAP) == {"FINISHED"},
      last["error"])
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
vest.data.attributes.remove(vest.data.attributes['heat "C"'])
report_run([vest], colours=False)
rep = stored()
v.targets[0].data_path = f'objects["{vest.name}"].data.attributes["position"].data[0].vector[2]'
refused_reader("a driver reading its position attribute", [other.name, "location"])
v.targets[0].data_path = f'objects["{vest.name}"].data.texspace_location[2]'
refused_reader("a driver reading its automatic texture space", [other.name, "location"])
vest.data.use_auto_texspace = False
check("... a texture space set by hand: pushed out", push([vest], gap_mm=GAP) == {"FINISHED"}, last["error"])
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
for frame in (1, 20):
    vest.data.keyframe_insert("use_auto_texspace", frame=frame)
check("... keyed off at every key: pushed out", push([vest], gap_mm=GAP) == {"FINISHED"}, last["error"])
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
report_run([vest], colours=False)
rep = stored()
vest.data.use_auto_texspace = True
vest.data.keyframe_insert("use_auto_texspace", frame=40)
scene.frame_set(1)
check("... keyed on at frame 40: pushed out at frame 1", push([vest], gap_mm=GAP) == {"FINISHED"}, last["error"])
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
report_run([vest], colours=False)
rep = stored()
ran = push([vest], gap_mm=GAP, use_range=True, frame_start=1, frame_end=40, frame_step=39)
check("... and refused over frames 1 and 40, naming the driver at frame 40", ran == {"CANCELLED"}
      and other.name in last["error"] and "frame 40" in last["error"] and np.array_equal(mesh_points(vest), co0)
      and stored() == rep, last["error"])
vest.data.animation_data_clear()
vest.data.use_auto_texspace = False
vest.data.keyframe_insert("use_auto_texspace", frame=1)
vest.data.use_auto_texspace = True
vest.data.keyframe_insert("use_auto_texspace", frame=2)
curve = next(c for c in PB._fcurves(vest.data.animation_data.action,
                                    getattr(vest.data.animation_data, "action_slot", None))
             if c.data_path == "use_auto_texspace")
curve.convert_to_samples(1, 3)                           # sampled points, no keys
scene.frame_set(1)
ran = push([vest], gap_mm=GAP, use_range=True, frame_start=1, frame_end=2)
check("... turned on at frame 2 by a sampled curve (no keys): refused over frames 1-2, naming frame 2",
      ran == {"CANCELLED"} and other.name in last["error"] and "frame 2" in last["error"]
      and np.array_equal(mesh_points(vest), co0) and stored() == rep, last["error"])
vest.data.animation_data_clear()
scene.frame_set(1)
vest.data.use_auto_texspace = True
v.targets[0].data_path = f'objects["{vest.name}"].data.vertices[0].undeformed_co[2]'
refused_reader("a driver reading a vertex's undeformed position", [other.name, "location"])
v.targets[0].data_path = f'objects["{vest.name}"].data.vertices[0].co[2]'
fc.mute = True
check("a muted driver reading a vertex: pushed out", push([vest], gap_mm=GAP) == {"FINISHED"}, last["error"])
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
report_run([vest], colours=False)
rep = stored()
fc.mute = False
refused_reader("... once it isn't muted", [other.name, "location"])
v.targets[0].data_path = 'objects["Removed"].data.vertices[0].co[2]'
check("a driver reading a removed object's vertices (it names nothing now): pushed out",
      push([vest], gap_mm=GAP) == {"FINISHED"}, last["error"])
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
report_run([vest], colours=False)
rep = stored()
v.type = "CONTEXT_PROP"
v.targets[0].context_property = "ACTIVE_SCENE"
v.targets[0].data_path = f'objects["{vest.name}"].data.vertices[0].co[2]'
refused_reader("an Active Scene driver variable reading a vertex", [other.name, "location"])
other.driver_remove("location", 1)
del vest.data["stiffness"]
fc = other.driver_add("location", 0)
v = fc.driver.variables.new()
v.targets[0].id = vest
v.targets[0].data_path = "location[2]"
fc.driver.expression = "var"
check("a driver reading only the garment's location (not its vertices): pushed out",
      push([vest], gap_mm=GAP) == {"FINISHED"}, last["error"])
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
bpy.data.objects.remove(other)
report_run([vest], colours=False)
rep = stored()

# --- what reads the report Push Out rewrites: the skin, a rig or a garment that follows a driver reading it (as
# Blender says when asked what a write of the driver's holder reaches: `_check_report`) is refused before anything
# changes, whatever route the reader takes (a driver, a speaker's, an Active Scene variable) and at whatever frame it
# acts. Were that missed: once the report is written, every sampled frame is shown again, and a skin that moves is
# refused, given back
ask_report = PO._check_report


def keyed_on_at_2(con, path):
    """Key a bone constraint's influence (the rig's `path`) 0 at frame 1 and 1 at frame 2. Returns what undoes it."""
    had = arm.animation_data.action if arm.animation_data else None
    con.influence = 0.0
    arm.keyframe_insert(path, frame=1)
    con.influence = 1.0
    arm.keyframe_insert(path, frame=2)

    def undo():
        arm.keyframe_delete(path, frame=1)
        arm.keyframe_delete(path, frame=2)
        made = arm.animation_data.action
        if made is not None and made != had:
            arm.animation_data.action = had
            bpy.data.actions.remove(made)
    return undo


def refused_report_reader(label, **kw):
    arm.update_tag()                                     # a driver just added reads the report from now on
    bpy.context.view_layer.update()
    loc = body.matrix_world.translation.copy()
    PO._check_report = ask_report
    ran = push([vest], gap_mm=GAP, **kw)
    check(f"the report read by {label}: refused before anything changes, naming the skin and the report",
          ran == {"CANCELLED"} and body.name in last["error"].split(" follow")[0]
          and "the Penetration Report on" in last["error"] and np.array_equal(mesh_points(vest), co0)
          and stored() == rep and (body.matrix_world.translation - loc).length < 1e-9, last["error"])
    PO._check_report = lambda *a, **k: None               # from here on, the measuring alone
    ran = push([vest], gap_mm=GAP, **kw)
    bpy.context.view_layer.update()
    check("... and were it not asked of Blender: refused once the report is written, the garment, the report and the "
          "skin as they were", ran == {"CANCELLED"} and "Penetration Report is written" in last["error"]
          and np.array_equal(mesh_points(vest), co0) and stored() == rep
          and (body.matrix_world.translation - loc).length < 1e-9, last["error"])


x0 = body.location.x
fc = body.driver_add("location", 0)
v = fc.driver.variables.new()
v.targets[0].id = arm
v.targets[0].data_path = f'["{PB.PROP_REPORT}"]["under"]'
fc.driver.expression = f"{x0!r} + var * 0.0001"
bpy.context.view_layer.update()
refused_report_reader("a driver on the skin")
v.type = "CONTEXT_PROP"
v.targets[0].context_property = "ACTIVE_SCENE"
v.targets[0].data_path = f'objects["{arm.name}"].original["{PB.PROP_REPORT}"]["under"]'
bpy.context.view_layer.update()
scene.frame_set(2)
refused_report_reader("an Active Scene variable, over frame 1 from frame 2", use_range=True, frame_start=1,
                      frame_end=1)
scene.frame_set(1)
body.driver_remove("location", 0)
spk = bpy.data.objects.new("Spk", bpy.data.speakers.new("Spk"))
scene.collection.objects.link(spk)
fc = spk.data.driver_add("volume")
v = fc.driver.variables.new()
v.targets[0].id = arm
v.targets[0].data_path = f'["{PB.PROP_REPORT}"]["under"]'
fc.driver.expression = "min(1.0, var * 0.01)"
fc = body.driver_add("location", 0)
v = fc.driver.variables.new()
v.targets[0].id_type = "SPEAKER"
v.targets[0].id = spk.data
v.targets[0].data_path = "volume"
fc.driver.expression = f"{x0!r} + var * 0.01"
bpy.context.view_layer.update()
refused_report_reader("a speaker's driver the skin reads")
body.driver_remove("location", 0)
bpy.data.objects.remove(spk)
bpy.data.speakers.remove(bpy.data.speakers["Spk"])
body.location.x = x0
bpy.context.view_layer.update()
mat = bpy.data.materials.new("Reads")
mat.use_nodes = True
value = mat.node_tree.nodes.new("ShaderNodeValue")
fc = mat.node_tree.driver_add(f'nodes["{value.name}"].outputs[0].default_value')
v = fc.driver.variables.new()
v.targets[0].id = arm
v.targets[0].data_path = f'original["{PB.PROP_REPORT}"]["under"]'
fc.driver.expression = "var"
auto = bpy.context.preferences.filepaths.use_scripts_auto_execute
bpy.context.preferences.filepaths.use_scripts_auto_execute = True    # `frame` in the expression below
z0 = vest.location.z
fc = vest.driver_add("location", 2)
v = fc.driver.variables.new()
v.targets[0].id = arm
v.targets[0].data_path = f'["{PB.PROP_REPORT}"]["under"]'
fc.driver.expression = f"{z0!r} - 0.004 * (1 - min(var, 1)) * (frame > 1.5)"
arm.update_tag()
bpy.context.view_layer.update()
scene.frame_set(2)
ran = push([vest], gap_mm=GAP, use_range=True, frame_start=1, frame_end=1)
bpy.context.view_layer.update()
check("the garment's location read from the report at the frame shown only (frame 2, frames 1-1): refused, "
      "the garment, its location and the report as they were", ran == {"CANCELLED"}
      and "at the frame shown once the Penetration Report is written" in last["error"]
      and np.array_equal(mesh_points(vest), co0) and stored() == rep
      and abs(vest.matrix_world.translation.z - z0) < 1e-9, last["error"])
vest.driver_remove("location", 2)
vest.location.z = z0
scene.frame_set(1)
off = vest.modifiers.new("Del", "NODES")
fc = off.driver_add("show_viewport")
v = fc.driver.variables.new()
v.targets[0].id = arm
v.targets[0].data_path = f'["{PB.PROP_REPORT}"]["under"]'
fc.driver.expression = "1 - min(var, 1)"
arm.update_tag()
bpy.context.view_layer.update()
ran = push([vest], gap_mm=GAP)
check("a modifier of the garment switched on by the report: refused naming it, garment and report as they were",
      ran == {"CANCELLED"} and "Del" in last["error"] and np.array_equal(mesh_points(vest), co0) and stored() == rep,
      last["error"])
vest.modifiers.remove(off)
shield = vest.vertex_groups.new(name="Shield")
d = int(dent[0])
shield.add([d], 0.0, "REPLACE")
k = next(i for i, e in enumerate(vest.data.vertices[d].groups) if e.group == shield.index)
fc = vest.data.driver_add(f"vertices[{d}].groups[{k}].weight")
v = fc.driver.variables.new()
v.targets[0].id = arm
v.targets[0].data_path = f'["{PB.PROP_REPORT}"]["under"]'
fc.driver.expression = "1 - min(var, 1)"
arm.update_tag()
bpy.context.view_layer.update()
ran = push([vest], gap_mm=GAP, protect="Shield")
check("a moved vertex's Protect weight raised by the report: refused, garment and report as they were",
      ran == {"CANCELLED"} and np.array_equal(mesh_points(vest), co0) and stored() == rep, last["error"])
vest.data.driver_remove(f"vertices[{d}].groups[{k}].weight")
vest.vertex_groups.remove(shield)
bone = next(vg.name for vg in vest.vertex_groups if vg.name in arm.data.bones)
fc = arm.data.driver_add(f'bones["{bone}"].bbone_segments')
v = fc.driver.variables.new()
v.targets[0].id = arm
v.targets[0].data_path = f'["{PB.PROP_REPORT}"]["under"]'
fc.driver.expression = "1 + 3 * (1 - min(var, 1))"
arm.update_tag()
bpy.context.view_layer.update()
ran = push([vest], gap_mm=GAP)
check("a bone of the garment given B-Bone segments by the report: refused, garment and report as they were",
      ran == {"CANCELLED"} and np.array_equal(mesh_points(vest), co0) and stored() == rep, last["error"])
arm.data.driver_remove(f'bones["{bone}"].bbone_segments')
arm.data.bones[bone].bbone_segments = 1
panel = bpy.data.objects.new("Panel", bpy.data.meshes.new("Panel"))
panel.data.from_pydata([(0, 0, 0), (0, 0.1, 0), (0, 0, 0.1)], [], [(0, 1, 2)])
panel.location = (3.0, 0.0, 1.0)
scene.collection.objects.link(panel)
panel.modifiers.new("Armature", "ARMATURE").object = arm
fc = panel.driver_add("scale", 0)
v = fc.driver.variables.new()
v.targets[0].id = arm
v.targets[0].data_path = f'["{PB.PROP_REPORT}"]["under"]'
fc.driver.expression = "1 + (1 - min(var, 1)) * (frame > 1.5)"
arm.update_tag()
bpy.context.view_layer.update()
scene.frame_set(2)
ran = push([panel], gap_mm=GAP, use_range=True, frame_start=1, frame_end=1)
bpy.context.view_layer.update()
check("a flat garment scaled by the report at the frame shown only (its points unchanged): refused, its scale and "
      "the report as they were", ran == {"CANCELLED"} and "at the frame shown" in last["error"]
      and stored() == rep and abs(panel.matrix_world[0][0] - 1.0) < 1e-9, last["error"])
scene.frame_set(1)
bpy.data.objects.remove(panel)
bpy.context.preferences.filepaths.use_scripts_auto_execute = auto
bpy.context.view_layer.update()
PO._check_report = ask_report
relay = bpy.data.objects.new("Relay", None)               # a bone follows it at frame 2 only, it follows the report
scene.collection.objects.link(relay)
to_relay = arm.pose.bones["spine_04"].constraints.new("COPY_LOCATION")
to_relay.target = relay
undo_keys = keyed_on_at_2(to_relay, f'pose.bones["spine_04"].constraints["{to_relay.name}"].influence')
fc = relay.driver_add("color", 0)                         # its colour only: the bone doesn't follow that
v = fc.driver.variables.new()
v.targets[0].id = arm
v.targets[0].data_path = f'["{PB.PROP_REPORT}"]["under"]'
fc.driver.expression = "min(1.0, var * 0.1)"
arm.update_tag()
scene.frame_set(2)
pose_2 = np.array(arm.pose.bones["spine_04"].matrix)
scene.frame_set(1)
ran = push([vest], gap_mm=GAP)
scene.frame_set(2)
same_2 = np.array_equal(np.array(arm.pose.bones["spine_04"].matrix), pose_2)
scene.frame_set(1)
check("a bone constrained at frame 2 only to an object whose colour a driver sets by the report (the bone follows "
      "its location): pushed out, the pose at frame 2 as it was", ran == {"FINISHED"} and same_2
      and stored()["under"] == 0, last["error"])
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
relay.driver_remove("color", 0)
report_run([vest], colours=False)
rep = stored()
fc = relay.driver_add("location", 2)
v = fc.driver.variables.new()
v.targets[0].id = arm
v.targets[0].data_path = f'["{PB.PROP_REPORT}"]["under"]'
fc.driver.expression = "var * 0.005"
arm.update_tag()
scene.frame_set(2)
pose_2 = np.array(arm.pose.bones["spine_04"].matrix)
scene.frame_set(1)
ran = push([vest], gap_mm=GAP)
scene.frame_set(2)
same_2 = np.array_equal(np.array(arm.pose.bones["spine_04"].matrix), pose_2)
scene.frame_set(1)
check("a bone constrained at frame 2 only to an object a driver moves by the report, pushed at frame 1: refused "
      "naming the rig and the driver, the garment, the report and the pose at frame 2 as they were",
      ran == {"CANCELLED"} and arm.name in last["error"].split(" follow")[0] and "Relay (location)" in last["error"]
      and "Reads" not in last["error"] and np.array_equal(mesh_points(vest), co0) and stored() == rep and same_2,
      last["error"])
undo_keys()
arm.pose.bones["spine_04"].constraints.remove(to_relay)
named = bpy.data.objects.new(PB.PROP_REPORT, None)       # an object named as the report's key, on the way to the rig
scene.collection.objects.link(named)
named.parent = arm
v.type = "CONTEXT_PROP"
v.targets[0].context_property = "ACTIVE_SCENE"
v.targets[0].data_path = f'objects["{named.name}"].parent["{PB.PROP_REPORT}"]["under"]'
check("a driver reaching the report through an object named as its key is seen to read it",
      relay in [idb for idb, _ in PO._report_readers(arm)])
v.targets[0].data_path = f'objects["{named.name}"]["{PB.PROP_REPORT}"]'
check("... not one reading that object's own property of that name", PO._report_readers(arm)
      and relay not in [idb for idb, _ in PO._report_readers(arm)])
fc.driver.variables.remove(v)
fc.driver.use_self = True
fc.driver.expression = f'self.parent["{PB.PROP_REPORT}"]["under"] * 0.005'
check("... and one whose expression names the report's key (no variable) counts as reading it",
      relay in [idb for idb, _ in PO._report_readers(arm)])
fc.driver.type = "AVERAGE"                               # the expression is kept, and no longer evaluated
check("... not once the driver isn't scripted", fc.driver.expression.startswith("self.parent")
      and relay not in [idb for idb, _ in PO._report_readers(arm)])
given = [f.as_pointer() for _, f in PO._drivers()]
check("each driver of the file is looked at once", len(given) == len(set(given)) and len(given) >= 2,
      f"{len(given)} for {len(set(given))}")
bpy.data.objects.remove(named)
relay.driver_remove("location", 2)
relay.parent = arm
relay.matrix_parent_inverse = Matrix.Translation((3.0, 4.0, 5.0))
bpy.context.view_layer.update()
inverse = [tuple(row) for row in relay.matrix_parent_inverse]
fc = relay.driver_add("matrix_parent_inverse", 3)        # an element of a matrix: never written back
fc.driver.expression = "3.0"
bpy.context.view_layer.update()
inverse = [tuple(row) for row in relay.matrix_parent_inverse]
touched = PO._touch(fc)
check("a driven element of an object's matrix isn't written back to ask what follows it, the matrix as it was",
      not touched and [tuple(row) for row in relay.matrix_parent_inverse] == inverse, str(touched))
relay.driver_remove("matrix_parent_inverse", 3)
fc = relay.driver_add("location", 2)
fc.driver.expression = "0.25"
bpy.context.view_layer.update()
place = tuple(relay.location)
check("... an element of its location is, as it was", PO._touch(fc) and tuple(relay.location) == place
      and abs(place[2] - 0.25) < 1e-6, str(place))
bpy.data.objects.remove(relay)
for flag in ("hide_viewport", "hide_render"):            # the skin's own visibility, by the report
    fc = body.driver_add(flag)
    v = fc.driver.variables.new()
    v.targets[0].id = arm
    v.targets[0].data_path = f'["{PB.PROP_REPORT}"]["under"]'
    fc.driver.expression = "var < 0"
    arm.update_tag()
    bpy.context.view_layer.update()
    ran = push([vest], gap_mm=GAP)
    check(f"the skin's {flag} driven by the report: refused before anything changes, naming the skin, which shows "
          "as it did", ran == {"CANCELLED"} and body.name in last["error"].split(" follow")[0]
          and "the Penetration Report on" in last["error"] and np.array_equal(mesh_points(vest), co0)
          and stored() == rep and not getattr(body, flag), last["error"])
    body.driver_remove(flag)
    setattr(body, flag, False)
bpy.context.view_layer.update()
fc = vest.driver_add("color", 0)                          # the garment showing the count by its viewport colour
v = fc.driver.variables.new()
v.targets[0].id = arm
v.targets[0].data_path = f'["{PB.PROP_REPORT}"]["under"]'
fc.driver.expression = "min(1.0, var * 0.1)"
arm.update_tag()
bpy.context.view_layer.update()
ran = push([vest], gap_mm=GAP)
pushed = stored()
check("the garment's own viewport colour driven by the report: pushed out, the report what a fresh one measures",
      ran == {"FINISHED"} and pushed["under"] == 0 and report_run([vest], colours=False) == pushed, last["error"])
vest.driver_remove("color", 0)
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
report_run([vest], colours=False)
rep = stored()
keyed = bpy.data.objects.new("Keyed", None)               # a keyed matrix element, changed without a key since
scene.collection.objects.link(keyed)
keyed.parent = arm
keyed.matrix_parent_inverse = Matrix.Translation((0.003, 0.0, 0.0))
keyed.keyframe_insert("matrix_parent_inverse", index=12, frame=1)
scene.frame_set(3)
keyed.matrix_parent_inverse[0][3] = 0.007
held = [(i, path, index, value) for i, path, index, value in PB.animated_values() if i == keyed]
keyed.matrix_parent_inverse[0][3] = 0.003                 # what a change of frame leaves, on a refusal as on success
PB.write_back(held)
check("a keyed matrix element changed without a key is written back as it was held (what a refusal restores)",
      abs(keyed.matrix_parent_inverse[0][3] - 0.007) < 1e-9
      and [tuple(r) for r in keyed.matrix_parent_inverse] == [tuple(r) for r in Matrix.Translation((0.007, 0, 0))],
      str(keyed.matrix_parent_inverse[0][3]))
ran = push([vest], gap_mm=GAP, use_range=True, frame_start=1, frame_end=2)
check("an unkeyed change of a keyed matrix element (a parent inverse's X) at the frame shown is kept over a range",
      ran == {"FINISHED"} and scene.frame_current == 3 and len(held) == 1 and held[0][2] == 12
      and abs(held[0][3] - 0.007) < 1e-9 and abs(keyed.matrix_parent_inverse[0][3] - 0.007) < 1e-9,
      f"{held} {keyed.matrix_parent_inverse[0][3]:.4f} {last['error']}")
scene.frame_set(1)
bpy.data.objects.remove(keyed)
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
report_run([vest], colours=False)
rep = stored()
bpy.context.view_layer.update()
check("a material node's driver reading the report (nothing measured moves): pushed out",
      push([vest], gap_mm=GAP) == {"FINISHED"}, last["error"])
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
bpy.data.materials.remove(mat)

report_run([vest], colours=True)
rep = stored()
owned = P.owned_colours(vest.data)
cols = np.empty(len(owned.data) * 4, np.float32)
owned.data.foreach_get("color", cols)
vest.data.keyframe_insert(f'color_attributes["{owned.name}"].data[{int(dent[0])}].color', frame=1)
scene.frame_set(2)
ran = push([vest], gap_mm=GAP, use_range=True, frame_start=1, frame_end=1)
now_cols = np.empty_like(cols)
P.owned_colours(vest.data).data.foreach_get("color", now_cols)
check("the report's colours keyed (animation puts them back): refused naming the layer, all given back",
      ran == {"CANCELLED"} and owned.name in last["error"] and np.array_equal(mesh_points(vest), co0)
      and stored() == rep and np.array_equal(now_cols, cols), last["error"])
vest.data.animation_data_clear()
scene.frame_set(1)
report_run([vest], colours=False)
rep = stored()
# --- the skin or the rig following something that follows the garment: Blender says so when asked what a write of
# the garment's mesh reaches (`_check_followers`), at whatever frame the link acts: refused before anything changes.
# Were that missed, the copies, tried first, aren't followed, so it shows once the garments are written: refused
# then, and everything is as it was when the operator returns


def follow(pin_, owner, path, index):
    """Drive owner's `path` (element `index`) by how far the object `pin_` is from where it is now."""
    here = pin_.matrix_world.translation.copy()
    base = owner.path_resolve(path)[index]
    fc_ = owner.driver_add(path, index)
    for axis in "xyz":
        var = fc_.driver.variables.new()
        var.name, var.type = f"p{axis}", "TRANSFORMS"
        var.targets[0].id = pin_
        var.targets[0].transform_type = f"LOC_{axis.upper()}"
        var.targets[0].transform_space = "WORLD_SPACE"
    fc_.driver.expression = f"{base!r} + abs(px - {here.x!r}) + abs(py - {here.y!r}) + abs(pz - {here.z!r})"
    bpy.context.view_layer.update()


def pinned(obj, vertex):
    """An empty parented to a vertex of `obj`."""
    pin_ = bpy.data.objects.new("Pin", None)
    scene.collection.objects.link(pin_)
    pin_.parent, pin_.parent_type = obj, "VERTEX"
    pin_.parent_vertices[0] = int(vertex)
    bpy.context.view_layer.update()
    return pin_


def tied(label, obj, co, name, as_was):
    """Push `obj`, which the skin or the rig follows: refused up front naming `name`; and with the question to Blender
    left out, refused once the garment is written. Each time the garment, the report and `as_was()` hold on return."""
    ran_ = push([obj], gap_mm=GAP)
    check(f"{label}: refused before anything changes, naming it", ran_ == {"CANCELLED"}
          and name in last["error"].split(" follow")[0] and f"the vertices of {obj.name}" in last["error"]
          and np.array_equal(mesh_points(obj), co)
          and stored() == rep and as_was(), last["error"])
    ask = PO._check_followers
    PO._check_followers = lambda *a, **kw: None
    try:
        ran_ = push([obj], gap_mm=GAP)
    finally:
        PO._check_followers = ask
    check("... and were it not asked of Blender: refused once the garment is written, all as it was on return",
          ran_ == {"CANCELLED"} and "Nothing was changed" in last["error"] and np.array_equal(mesh_points(obj), co)
          and stored() == rep and as_was(), last["error"])


pin = pinned(vest, dent[0])
x0 = body.location.x
follow(pin, body, "location", 0)
loc = body.matrix_world.translation.copy()
tied("the skin's location following an object parented to a vertex of the garment", vest, co0, body.name,
     lambda: (body.matrix_world.translation - loc).length < 1e-9)
check("... the measuring refusal said the skin or the rig changes", "the skin or the rig changes" in last["error"],
      last["error"])
body.driver_remove("location", 0)
body.location.x = x0
fc = body.driver_add("hide_viewport")                     # the skin hidden as the garment's vertex moves
var = fc.driver.variables.new()
var.name, var.type = "pz", "TRANSFORMS"
var.targets[0].id = pin
var.targets[0].transform_type, var.targets[0].transform_space = "LOC_Y", "WORLD_SPACE"
fc.driver.expression = f"abs(pz - {pin.matrix_world.translation.y!r}) > 0.0001"
bpy.context.view_layer.update()
tied("the skin's visibility following it", vest, co0, body.name, lambda: not body.hide_viewport)
body.driver_remove("hide_viewport")
body.hide_viewport = False
bpy.data.objects.remove(pin)
to_vest = body.constraints.new("COPY_LOCATION")           # the garment's location, not its vertices
to_vest.target = vest
bpy.context.view_layer.update()
check("the skin following the garment's location by a constraint (not its vertices): pushed out",
      push([vest], gap_mm=GAP) == {"FINISHED"}, last["error"])
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
body.constraints.remove(to_vest)
bpy.context.view_layer.update()
report_run([vest], colours=False)
rep = stored()
flat = bpy.data.meshes.new("Flat")
flat.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
flat = bpy.data.objects.new("Flat", flat)
scene.collection.objects.link(flat)
bpy.context.view_layer.update()
print_1 = PO._skin_print(bpy.context, [flat])
flat.scale.z = 2.0
bpy.context.view_layer.update()
check("a flat mesh scaled across its plane (its points where they were) doesn't show as it did",
      PO._skin_print(bpy.context, [flat]) != print_1)
seen_as = PO._visibility([flat])
flat.hide_viewport = True
check("... and hidden in viewports, it isn't as visible as it was", PO._visibility([flat]) != seen_as)
bpy.data.meshes.remove(flat.data)
loose = garment("Loose", near(chest, 0.08), dent=near(chest, 0.02))        # unbound: the rig can follow it
ldent = np.flatnonzero([len(v.groups) > 0 for v in loose.data.vertices])
loose_co = mesh_points(loose).copy()
pin = pinned(loose, ldent[0])
spine = arm.pose.bones["spine_04"]
follow(pin, arm, 'pose.bones["spine_04"].location', 0)
report_run([loose], colours=False)
rep = stored()
pose = np.array(spine.matrix)
tied("a bone of the rig following an object parented to a vertex of an unbound garment", loose, loose_co, arm.name,
     lambda: np.array_equal(np.array(spine.matrix), pose))
check("... the measuring refusal said the skin or the rig changes", "the skin or the rig changes" in last["error"],
      last["error"])
arm.driver_remove('pose.bones["spine_04"].location', 0)
spine.location = (0.0, 0.0, 0.0)
copy_loc = spine.constraints.new("COPY_LOCATION")          # on at frame 2 only: the pose shown doesn't follow
copy_loc.target = pin
undo_keys = keyed_on_at_2(copy_loc, f'pose.bones["spine_04"].constraints["{copy_loc.name}"].influence')
scene.frame_set(2)
pose_2 = np.array(spine.matrix)
scene.frame_set(1)
ran = push([loose], gap_mm=GAP)
scene.frame_set(2)
same_2 = np.array_equal(np.array(spine.matrix), pose_2)
scene.frame_set(1)
check("a bone constrained to that object at frame 2 only, pushed at frame 1: refused naming the rig, its pose at "
      "frame 2 as it was", ran == {"CANCELLED"} and f"{arm.name} follow the vertices of Loose" in last["error"]
      and np.array_equal(mesh_points(loose), loose_co) and stored() == rep and same_2
      and not np.array_equal(pose_2, pose), last["error"])
undo_keys()
spine.constraints.remove(copy_loc)
bpy.data.objects.remove(pin)
bpy.data.meshes.remove(loose.data)
bpy.context.view_layer.update()
report_run([vest], colours=False)
rep = stored()

# --- a driver reading the shape of an object that follows the garment (its bound box: Blender doesn't evaluate the
# driver again when the garment is written): refused naming it; muted, the follower just follows
tree = bpy.data.node_groups.new("Takes", "GeometryNodeTree")
tree.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
info, group_out = tree.nodes.new("GeometryNodeObjectInfo"), tree.nodes.new("NodeGroupOutput")
info.inputs["Object"].default_value = vest
tree.links.new(info.outputs["Geometry"], group_out.inputs[0])
taker = bpy.data.objects.new("Taker", bpy.data.meshes.new("Taker"))
taker.data.from_pydata([(0.0, 0.0, 0.0)], [], [])
taker.data.attributes.new("heat", "FLOAT", "POINT").data[0].value = 2.0
scene.collection.objects.link(taker)
taker.modifiers.new("Nodes", "NODES").node_group = tree
helper = bpy.data.objects.new("Helper", None)
scene.collection.objects.link(helper)
fc = helper.driver_add("location", 2)
var = fc.driver.variables.new()
var.targets[0].id = taker
var.targets[0].data_path = "bound_box[0][1]"
fc.driver.expression = "var"
bpy.context.view_layer.update()
ran = push([vest], gap_mm=GAP)
check("a driver reading the bound box of an object that takes the garment's geometry: refused naming the driver, "
      "nothing changed", ran == {"CANCELLED"} and "Helper (location)" in last["error"]
      and "follows the vertices of Vest" in last["error"] and np.array_equal(mesh_points(vest), co0)
      and stored() == rep, last["error"])
fc.mute = True
check("... muted: pushed out", push([vest], gap_mm=GAP) == {"FINISHED"}, last["error"])
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
fc.mute = False
var.targets[0].id_type = "MESH"
var.targets[0].id = taker.data
var.targets[0].data_path = 'attributes["heat"].data[0].value'
bpy.context.view_layer.update()
check("... reading that object's own mesh datablock instead (not what it shows: nothing changes it): pushed out",
      push([vest], gap_mm=GAP) == {"FINISHED"} and helper.location.z == 2.0, last["error"])
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
var.targets[0].id_type = "OBJECT"
var.targets[0].id = taker
var.targets[0].data_path = 'original.data.attributes["heat"].data[0].value'
bpy.context.view_layer.update()
check("... or through the object's original: pushed out", push([vest], gap_mm=GAP) == {"FINISHED"}, last["error"])
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
taker.data.use_auto_texspace = False
reads = {}
taker.name = "Taker.original.high"                       # a name can hold anything, a step's name too
by_name = f'objects["{taker.name}"]'
for id_type, idb, path in (("OBJECT", taker, "bound_box[0][1]"), ("OBJECT", taker, "data.vertices[0].co[2]"),
                           ("OBJECT", taker, "dimensions[0]"), ("OBJECT", taker, "original.bound_box[0][1]"),
                           ("SCENE", scene, f"{by_name}.bound_box[0][2]"),
                           ("SCENE", scene, f"{by_name}.data.vertices[0].co[2]"),
                           ("OBJECT", taker, "data.texspace_size[0]"),
                           ("MESH", taker.data, "texspace_size[0]"), ("MESH", taker.data, "vertices[0].co[2]"),
                           ("OBJECT", taker, "original.data.vertices[0].co[2]"),
                           ("SCENE", scene, f"{by_name}.original.data.vertices[0].co[2]"),
                           ("OBJECT", taker, "location[2]")):
    var.targets[0].id_type = id_type
    var.targets[0].id = idb
    var.targets[0].data_path = path
    reads[f"{id_type} {path}"] = PO._reads_geometry(taker, var, True, True)
check("of an object that follows, a driver reads what it shows (its bound box and dimensions, its original's too; "
      "data.; whatever its name holds), not its mesh datablock, its original's, a texture space set by hand or its "
      "location", [on for on in reads.values()] == [True] * 6 + [False] * 6, str(reads))
var.targets[0].id_type = "OBJECT"
var.targets[0].id = taker
var.targets[0].data_path = "original.bound_box[0][1]"
bpy.context.view_layer.update()
report_run([vest], colours=False)
rep = stored()
ran = push([vest], gap_mm=GAP)
check("a driver reading the bound box of that object's original (it follows what the object shows): refused, "
      "nothing changed", ran == {"CANCELLED"} and "Helper (location)" in last["error"]
      and np.array_equal(mesh_points(vest), co0) and stored() == rep, last["error"])
bpy.data.objects.remove(helper)
bpy.data.objects.remove(taker)
bpy.data.node_groups.remove(tree)
bpy.context.view_layer.update()
report_run([vest], colours=False)
rep = stored()

# --- a copy that doesn't show where the garment does (a driver on the object's own name): refused, nothing changes
auto_exec = bpy.context.preferences.filepaths.use_scripts_auto_execute
bpy.context.preferences.filepaths.use_scripts_auto_execute = True   # a driver's Python expression runs
fc = vest.driver_add("location", 2)
fc.driver.use_self = True
fc.driver.expression = f"{vest.location.z!r} - (0.02 if self.name.startswith('mfb') else 0.0)"
bpy.context.view_layer.update()
ran = push([vest], gap_mm=GAP)
check("a copy that shows elsewhere (a driver on the object's name): refused, nothing changed", ran == {"CANCELLED"}
      and "a copy of Vest" in last["error"] and np.array_equal(mesh_points(vest), co0) and stored() == rep,
      last["error"])
vest.driver_remove("location", 2)
real_enter = PO._Trial.__enter__


def armature_off(self):
    """A copy whose Armature is off, its starting points and transform the garment's (at its rest pose)."""
    out = real_enter(self)
    self.tmp.modifiers["Armature"].show_viewport = False
    return out


PO._Trial.__enter__ = armature_off
ran = push([vest], gap_mm=GAP)
PO._Trial.__enter__ = real_enter
check("a copy whose Armature is off: refused, nothing changed", ran == {"CANCELLED"}
      and "a copy of Vest" in last["error"] and np.array_equal(mesh_points(vest), co0) and stored() == rep,
      last["error"])
off = vest.modifiers.new("Smooth", "SMOOTH")
off.show_viewport = False


def other_setting(self):
    """A copy whose modifier that is off in the viewport (on both) has another setting."""
    out = real_enter(self)
    self.tmp.modifiers["Smooth"].invert_vertex_group = True
    return out


PO._Trial.__enter__ = other_setting
ran = push([vest], gap_mm=GAP)
PO._Trial.__enter__ = real_enter
check("a setting of a modifier off on both the garment and its copy: pushed out", ran == {"FINISHED"}, last["error"])
vest.modifiers.remove(off)
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
report_run([vest], colours=False)
rep = stored()
bpy.context.preferences.filepaths.use_scripts_auto_execute = auto_exec
bpy.context.view_layer.update()

# --- a failure while making the copy: given back, no copy left
counts = (len(bpy.data.objects), len(bpy.data.meshes))
real_link = PO._link


def broken_link(*a):
    raise RuntimeError("link broke")


PO._link = broken_link
with contextlib.redirect_stderr(io.StringIO()):
    ran = push([vest], gap_mm=GAP)
PO._link = real_link
check("a failure linking the copy: cancelled, nothing changed, no object or mesh left behind", ran == {"CANCELLED"}
      and (len(bpy.data.objects), len(bpy.data.meshes)) == counts and np.array_equal(mesh_points(vest), co0)
      and stored() == rep, f"{counts} -> {(len(bpy.data.objects), len(bpy.data.meshes))} {last['error']}")

# --- the candidates are tried on a copy: the garment holds no other coordinates than its own and the pushed ones
held_at = []


def watch(scene_, depsgraph):
    held_at.append(mesh_points(vest).astype(np.float32))


n_meshes = len(bpy.data.meshes)
real_put_back, refused_first = U.put_back, []


def put_back_first(moved, seed, before, after_):
    """The first time, every moved neighbour counts as newly under: put back, its falloff never written."""
    if not refused_first:
        refused_first.append(np.asarray(moved, bool) & ~np.asarray(seed, bool))
        return refused_first[0].copy()
    return real_put_back(moved, seed, before, after_)


U.put_back = put_back_first
bpy.app.handlers.depsgraph_update_post.append(watch)
ran = push([vest], gap_mm=GAP)
bpy.app.handlers.depsgraph_update_post.remove(watch)
U.put_back = real_put_back
final = mesh_points(vest).astype(np.float32)
start = co0.astype(np.float32)
put = refused_first[0] if refused_first else np.zeros(len(start), bool)
check("tried on a copy: each vertex of the garment holds only its own or its pushed place, the neighbours put back "
      "on the copies never move, and no copy is left", ran == {"FINISHED"} and len(held_at) > 0 and put.any()
      and (final != start).any(1).any() and (final[put] == start[put]).all()
      and all(((h == start).all(1) | (h == final).all(1)).all() for h in held_at)
      and not any(n.startswith("mfb_push_out_trial") for n in bpy.data.objects.keys())
      and len(bpy.data.meshes) == n_meshes,
      f"{len(held_at)} updates")
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
bpy.context.view_layer.update()
try:
    vest.data.attributes.new("heat", "FLOAT", "POINT")
    vest.data.keyframe_insert('attributes["heat"].domain', frame=1)
    check("a key on an attribute's domain (not an element's value): pushed out",
          push([vest], gap_mm=GAP) == {"FINISHED"}, last["error"])
except (TypeError, RuntimeError) as e:
    print(f"(an attribute's domain can't be keyed here: {e})")
vest.data.animation_data_clear()
if "heat" in vest.data.attributes:
    vest.data.attributes.remove(vest.data.attributes["heat"])
vest.data.vertices.foreach_set("co", co0.astype(np.float32).ravel())
vest.data.update()
twin = bpy.data.objects.new("Twin", vest.data)
scene.collection.objects.link(twin)
refused("a mesh shared with another object", [vest], "shares its mesh")
bpy.data.objects.remove(twin)
refused("a missing Protect group", [vest], "no Nope vertex group", protect="Nope")
loose = garment("Loose", near(chest + np.array([0, 0, -0.3]), 0.05), dent=near(chest + np.array([0, 0, -0.3]), 0.01))
loose.modifiers.new("Smooth", "SMOOTH")
refused("a valid garment selected with a refused one", [vest, loose], "Smooth")
loose.modifiers.clear()
refused("an unbound garment over a frame range", [loose], "no Armature modifier", use_range=True, frame_start=1,
        frame_end=2)
check("an unbound garment as it shows: pushed out", push([loose], gap_mm=GAP) == {"FINISHED"}
      and (clearance(loose)[0][P.under(*clearance(loose))].size == 0), last["error"])

# --- a failure after the meshes are written: everything given back
loose_co = mesh_points(loose).copy()
for o in (vest, loose):
    report_run([o], colours=True)                         # each carries the report's colour layer
cols_before = {}
for o in (vest, loose):
    a = P.owned_colours(o.data)
    cols_before[o.name] = np.empty(len(a.data) * 4, np.float32)
    a.data.foreach_get("color", cols_before[o.name])
loose.data.vertices.foreach_set("co", (loose_co + np.array([0, 0.003, 0])).astype(np.float32).ravel())   # in again
loose.data.update()
loose_in = mesh_points(loose).copy()
rep = stored()
calls = [0]
_refresh = PO._refresh


def failing(obj, *a):
    calls[0] += 1
    if calls[0] == 2:
        raise RuntimeError("forced")
    return _refresh(obj, *a)


PO._refresh = failing
with contextlib.redirect_stderr(io.StringIO()) as trace:      # the traceback Push Out prints for an unknown error
    ran = push([vest, loose], gap_mm=GAP)
PO._refresh = _refresh
cols_now = {}
for o in (vest, loose):
    a = P.owned_colours(o.data)
    cols_now[o.name] = np.empty(len(a.data) * 4, np.float32)
    a.data.foreach_get("color", cols_now[o.name])
check("a failure refreshing the second garment's colours: refused", ran == {"CANCELLED"}
      and "forced" in last["error"] and calls[0] == 2 and "forced" in trace.getvalue(), last["error"])
check("... every garment, the report and the colour layers are given back",
      np.array_equal(mesh_points(vest), co0) and np.array_equal(mesh_points(loose), loose_in) and stored() == rep
      and all(np.array_equal(cols_now[k], cols_before[k]) for k in cols_now))

# --- the report's colour layer is refreshed, a user's of the same name isn't
report_run([vest], colours=False)                       # the report's layer gone, a user's takes its name
user = vest.data.color_attributes.new(P.COLOUR_ATTR, "FLOAT_COLOR", "POINT")
user_cols = np.random.default_rng(1).random(len(user.data) * 4).astype(np.float32)
user.data.foreach_set("color", user_cols)
check("the vest is under the skin again (its dent)", report_run([vest], colours=True)["under"] == len(dent))
ours = P.owned_colours(vest.data)
check("the report's layer is suffixed beside the user's", ours is not None and ours.name != P.COLOUR_ATTR
      and vest.data.color_attributes[P.COLOUR_ATTR].data_type == "FLOAT_COLOR", ours and ours.name)
push([vest], gap_mm=GAP)
ours = P.owned_colours(vest.data)
c = np.empty(len(ours.data) * 4, np.float32)
ours.data.foreach_get("color", c)
want = P.ramp(*clearance(vest), 5.0)
u = np.empty(len(user_cols), np.float32)
vest.data.color_attributes[P.COLOUR_ATTR].data.foreach_get("color", u)
check("the report's layer shows the new measurement", np.allclose(c.reshape(-1, 4), want, atol=1e-4)
      and not (c.reshape(-1, 4)[:, 0] == 1.0).any())
check("the user's layer is unchanged", np.array_equal(u, user_cols))
check("the report on the armature has no stale worst vertex", stored()["under"] == 0
      and "worst_vertex" not in stored(), str(stored()))

# --- a crossing-only garment: nothing moved, its crossing faces reported
shoulder, elbow = bone_world("upperarm_l"), bone_world("lowerarm_l")
x, y, z = (shoulder[0] + elbow[0]) / 2, elbow[1], (shoulder[2] + elbow[2]) / 2
me = bpy.data.meshes.new("Blade")
me.from_pydata([(x, y - 0.25, z - 0.25), (x, y + 0.25, z - 0.25), (x, y + 0.25, z + 0.25), (x, y - 0.25, z + 0.25)],
               [(0, 1), (1, 2), (2, 3), (3, 0)], [(0, 1, 2, 3)])
blade = bpy.data.objects.new("Blade", me)
scene.collection.objects.link(blade)
blade_co = mesh_points(blade).copy()
push([blade], gap_mm=GAP)
level, msg = last["message"]
check("a crossing-only garment: nothing moved, its crossing face reported", np.array_equal(mesh_points(blade),
      blade_co) and "nothing to push" in msg and stored().get("crossing_faces") == 1, msg)
bpy.data.objects.remove(blade)

# --- the head rig of split skeletons, and a mirrored unbound garment, come later; first a range on the sleeve
wrist = bone_world("hand_l") - shoulder


def along_arm(p):
    t = (p - shoulder) @ wrist / (wrist @ wrist)
    off = np.linalg.norm(p - shoulder - t[:, None] * wrist, axis=1)
    return (t > 0.1) & (t < 0.95) & (off < 0.08 * UNIT)


sleeve = garment("Sleeve", along_arm)
bind_to([sleeve])
pb = arm.pose.bones["lowerarm_l"]
pb.rotation_mode = "XYZ"
best = None
for axis in range(3):
    for sign in (1, -1):
        e = Euler((0, 0, 0))
        e[axis] = sign * math.radians(120)
        pb.rotation_euler = e
        d = np.linalg.norm(bone_world("hand_l") - shoulder)
        if best is None or d < best[0]:
            best = (d, e.copy())
bent = best[1]
pb.rotation_euler = Euler((0, 0, 0))
pb.keyframe_insert("rotation_euler", frame=1)
pb.rotation_euler = bent
pb.keyframe_insert("rotation_euler", frame=10)
sleeve_co = mesh_points(sleeve).copy()
pre = []
for f in range(1, 11):                                  # the fixture's own measurement: which vertex, which frame
    scene.frame_set(f)
    pre.append(clearance(sleeve))
pre_s = np.stack([p[0] for p in pre])
pre_under = np.stack([P.under(*p) for p in pre])
deepest = np.argmin(np.where(pre_under, pre_s, np.inf), axis=0) + 1
at10 = np.flatnonzero(pre_under.any(0) & (deepest == 10) & ~np.stack([p[1] for p in pre]).any(0))
known = int(at10[np.argmin(pre_s[9, at10])]) if len(at10) else -1     # the deepest seed deepest at frame 10
scene.frame_set(4)
push([sleeve], gap_mm=GAP, use_range=True, frame_start=1, frame_end=10, frame_step=1)
check("the frame is given back after the range", scene.frame_current == 4, str(scene.frame_current))
level, msg = last["message"]
print("  ", msg)
g = last["garments"]["Sleeve"]
check("over frames 1-10 the sleeve has seeds deepest at the fully bent frame", known >= 0
      and known in set(g.seed_ids.tolist()), f"{len(g.seed_ids)} seeds, statuses {np.bincount(g.status, minlength=4)}")
scene.frame_set(10)
s, a = clearance(sleeve)
check(f"that seed (vertex {known}, {-pre_s[9, known]:.2f} mm deep) ends at least the gap above the skin at frame 10",
      known >= 0 and s[known] >= GAP - 0.05, f"{s[known]:.3f} mm")
scene.frame_set(1)
pushed_report = stored()
check("a Penetration Report over the same range agrees with what Push Out stored",
      report_run([sleeve], use_range=True, frame_start=1, frame_end=10, colours=False) == pushed_report,
      f"{pushed_report}")

# --- an unkeyed bent pose at a subframe, Frame Range off: the move is for that pose; frame and pose given back
sleeve.data.vertices.foreach_set("co", sleeve_co.astype(np.float32).ravel())
sleeve.data.update()
scene.frame_set(3, subframe=0.5)
pb.rotation_euler = bent
bpy.context.view_layer.update()
s_before, a_before = clearance(sleeve)
push([sleeve], gap_mm=GAP)
g = last["garments"]["Sleeve"]
s_after, a_after = clearance(sleeve)
check("at an unkeyed bent pose on a subframe: the seeds of that pose are pushed out",
      len(g.seed_ids) == int(P.under(s_before, a_before).sum()) > 0
      and (s_after[g.seed_ids[g.status == U.CLEARED]] >= GAP - 0.05).all(), f"{len(g.seed_ids)} seeds")
check("... the frame and the unkeyed pose are given back", scene.frame_current == 3
      and scene.frame_subframe == 0.5 and np.allclose(tuple(pb.rotation_euler), tuple(bent)))
sleeve.modifiers[0].use_deform_preserve_volume = True
push([sleeve], gap_mm=GAP, use_range=True, frame_start=1, frame_end=4)
check("... and on refusal", scene.frame_current == 3 and scene.frame_subframe == 0.5
      and np.allclose(tuple(pb.rotation_euler), tuple(bent)) and "Preserve Volume" in last["error"])
sleeve.modifiers[0].use_deform_preserve_volume = False
arm.animation_data_clear()
pb.rotation_euler = Euler((0, 0, 0))
scene.frame_set(1)

# --- the neck seam: a collar inside it moves while the seam is closed, not where it opens
quads = [p.vertices[:] for p in body.data.polygons]
tris = np.array([(q[0], q[k], q[k + 1]) for q in quads for k in range(1, len(q) - 1)])
rim = P.open_vertices(tris, len(body.data.vertices))
collar = garment("Collar", lambda p: rim, out_m=-0.001)
check("the collar is the body's neck rim, 1 mm inside", len(collar.data.vertices) == int(rim.sum()) > 50
      and P.under(*clearance(collar)).all(), str(len(collar.data.vertices)))
bind_to([collar])
collar_co = mesh_points(collar).copy()
head.keyframe_insert("location", index=2, frame=1)
head.location.z += 0.001
head.keyframe_insert("location", index=2, frame=2)
head.location.z -= 0.001
scene.frame_set(2)
open_at_2 = clearance(collar)[1]
scene.frame_set(1)
push([collar], gap_mm=GAP, falloff=0, use_range=True, frame_start=1, frame_end=2)
level, msg = last["message"]
check("over a range where the head moves 1 mm off the body: the collar vertices ambiguous there don't move",
      open_at_2.sum() > len(open_at_2) // 2 and np.array_equal(mesh_points(collar)[open_at_2],
                                                                collar_co[open_at_2]) and "open edge" in msg,
      f"{open_at_2.sum()} ambiguous at frame 2; {msg}")
head.animation_data_clear()
scene.frame_set(1)
push([collar], gap_mm=GAP, falloff=0)
s, a = clearance(collar)
check("with the seam closed: the collar's vertices are seeds and move out", not a.any()
      and (s >= GAP - 0.05).mean() > 0.9 and not P.under(s, a).any(), f"lowest {s.min():.3f} mm")

# --- a mirrored (negative scale) unbound garment
flip = Matrix.Diagonal((-1.0, 1.0, 1.0, 1.0))
mirror = garment("Mirror", near(chest, 0.08), dent=near(chest, 0.02), matrix=flip)
check("the mirrored garment's object has a negative scale and its dent is under",
      np.linalg.det(np.array(mirror.matrix_world)[:3, :3]) < 0 and P.under(*clearance(mirror)).sum() > 5)
push([mirror], gap_mm=GAP)
s, a = clearance(mirror)
mdent = np.flatnonzero([len(v.groups) > 0 for v in mirror.data.vertices])
check("mirrored, unbound: the seeds clear the skin by the gap", (s[mdent] >= GAP - 0.05).all()
      and not P.under(s, a).any(), f"lowest {s[mdent].min():.3f} mm")

# --- centimetres, the rig scaled unevenly, the garment's object turned, an unkeyed bent elbow
mfb.unregister()
reset_scene()
mfb.register()
PO.MFB_OT_push_out._message = spy
build("C", metres=False)
UNIT = 100.0
check("assembled in centimetres", abs(scene.unit_settings.scale_length - 0.01) < 1e-9)
arm.scale = (1.1, 0.9, 1.0)
arm.rotation_euler = Euler((0.0, 0.0, math.radians(20)))
bpy.context.view_layer.update()
shoulder = bone_world("upperarm_l")
wrist = bone_world("hand_l") - shoulder
forearm = shoulder + 0.75 * wrist
turned = Matrix.Translation((5.0, -3.0, 2.0)) @ Euler((0.3, 0.0, math.radians(90))).to_matrix().to_4x4()
cm_sleeve = garment("CmSleeve", along_arm, dent=near(forearm, 2.0), out_m=0.05, in_m=-0.2, matrix=turned)
bind_to([cm_sleeve])
pb = arm.pose.bones["lowerarm_l"]
pb.rotation_mode = "XYZ"
pb.rotation_euler = Euler((0, 0, 0))
pb.rotation_euler[next(i for i in range(3) if bent[i])] = 0.5 * bent[next(i for i in range(3) if bent[i])]
bpy.context.view_layer.update()
cdent = np.flatnonzero([len([g for g in v.groups if g.group == cm_sleeve.vertex_groups["Dent"].index]) > 0
                        for v in cm_sleeve.data.vertices])
s, a = clearance(cm_sleeve)
check("centimetres: the dent is under the skin at the bent pose", P.under(s, a)[cdent].mean() > 0.9,
      f"{P.under(s, a)[cdent].sum()} of {len(cdent)}")
push([cm_sleeve], gap_mm=GAP)
s, a = clearance(cm_sleeve)
g = last["garments"]["CmSleeve"]
check("centimetres, uneven rig scale, turned garment, bent elbow: the seeds clear the skin by the gap",
      len(g.seed_ids) and (s[g.seed_ids] >= GAP - 0.05).all() and (g.status == U.CLEARED).all(),
      f"{len(g.seed_ids)} seeds, lowest {s[g.seed_ids].min():.3f} mm" if len(g.seed_ids) else last["error"])

# --- split skeletons: a garment bound to the head rig is refused
mfb.unregister()
reset_scene()
mfb.register()
res = build("S", combine_skeletons=False)
head_arm = head.parent
cap = garment("Cap", lambda p: p[:, 2] > np.percentile(p[:, 2], 90), source=head)
mod = cap.modifiers.new("Armature", "ARMATURE")
mod.object = head_arm
refused("an Armature on the head rig (split skeletons)", [cap], "head rig")

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush()
os._exit(1 if fails else 0)
