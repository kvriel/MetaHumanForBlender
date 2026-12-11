"""Headless test of the Fit Report (Expression Editor, Neutral Pose tab).

blender -b --factory-startup --python tests/blender_fit_report_test.py -- <head.dna> <out_dir>
"""
import os
import sys
import traceback
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _testutil import reset_scene  # noqa: E402
import mfb  # noqa: E402
from mfb.blender import export_ue, expression_ui as XU, fit_report as FR  # noqa: E402
from mfb.core import fit as F  # noqa: E402
from mfb.blender.assemble import AssembleOptions, assemble  # noqa: E402

head_path, out = sys.argv[sys.argv.index("--") + 1:][:2]
out = Path(out)
out.mkdir(parents=True, exist_ok=True)
reset_scene()
bpy.ops.wm.save_as_mainfile(filepath=str(out / "fit_test.blend"))
mfb.register()
res = assemble(AssembleOptions(head_dna=head_path, name="F", materials=False))
arm = res["armatures"]["head"]
st = bpy.context.scene.mfb_expr
results = []


def check(label, cond, detail=""):
    results.append(bool(cond))
    print(f"[{'PASS' if cond else 'FAIL'}] {label}{' - ' + str(detail) if detail != '' else ''}")


def mesh_from(name, points, faces_from):
    """A plain mesh object with these world-space points and the faces of `faces_from`'s mesh."""
    polys = [list(p.vertices) for p in faces_from.data.polygons]
    me = bpy.data.meshes.new(name)
    me.from_pydata(np.asarray(points).tolist(), [], polys)
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def run():
    try:
        return bpy.ops.mfb.expr_fit_report()
    except RuntimeError as exc:                     # an operator's ERROR report raises in background mode
        return str(exc)


def report():
    return dict(arm[FR.PROP_REPORT])


def layer_of(coll, lc=None):
    """The view layer's entry for a collection, at any depth."""
    lc = lc or bpy.context.view_layer.layer_collection
    if lc.collection == coll:
        return lc
    return next((x for x in (layer_of(coll, c) for c in lc.children) if x is not None), None)


def group_weights(obj):
    g = obj.vertex_groups.get(FR.REGION_GROUP)
    return None if g is None else [(v.index, w.weight) for v in obj.data.vertices for w in v.groups
                                   if w.group == g.index]


def offset_copy(name, head, distance):
    """The head's Basis, in world space, moved `distance` (Blender units) along its vertex normals."""
    pts = XU._world(head, XU._basis_coords(head))
    plain = mesh_from(name + "_n", pts, head)
    n = np.zeros(len(pts) * 3, np.float32)
    plain.data.vertices.foreach_get("normal", n)
    bpy.data.objects.remove(plain)
    return mesh_from(name, pts + distance * n.reshape(-1, 3), head)


try:
    st.armature = arm
    st.mode = "NEUTRAL"
    head = XU._head_mesh(arm)
    dna_mesh = XU._dna(arm).meshes[int(head["mfb_mesh_index"])]
    region = F.face_region(len(dna_mesh.positions), dna_mesh.uvs, dna_mesh.layout_positions, dna_mesh.layout_uvs,
                           dna_mesh.faces)
    basis = XU._world(head, XU._basis_coords(head))

    # --- refusals
    st.fit_reference = None
    r = run()
    check("no reference: refused", r != {"FINISHED"} and FR.PROP_REPORT not in arm, r)
    st.fit_reference = head
    r = run()
    check("the head as its own reference: refused", r != {"FINISHED"} and "head itself" in str(r), r)
    dots = bpy.data.objects.new("dots", bpy.data.meshes.new("dots"))
    dots.data.from_pydata([(0, 0, 0), (1, 0, 0)], [], [])
    bpy.context.scene.collection.objects.link(dots)
    st.fit_reference = dots
    r = run()
    check("a reference without faces: refused", r != {"FINISHED"} and "no faces" in str(r), r)

    # --- a copy of the head: every value 0
    same = mesh_from("ref_same", basis, head)
    st.fit_reference = same
    r = run()
    rep = report()
    check("a copy of the head: every value is 0", r == {"FINISHED"} and rep["max_mm"] < 1e-3
          and rep["count"] == int(region.sum()) and rep["region"] == "face region" and rep["reference"] == same.name,
          rep)
    check("the status line gives it", st.status.startswith(f"Fit to {same.name}: median 0.00 mm"), st.status)
    attr = head.data.color_attributes.get(F.COLOUR_ATTR)
    colours = np.zeros(len(head.data.vertices) * 4, np.float32)
    if attr is not None:
        attr.data.foreach_get("color", colours)
    colours = colours.reshape(-1, 4)
    check("the head is coloured: blue on the region, grey elsewhere",
          attr is not None and attr.domain == "POINT" and head.data.color_attributes.active_color_name == attr.name
          and np.all(colours[region, 2] > 0.9) and np.allclose(colours[~region, :3], 0.35))

    # --- a copy moved 5 mm along its normals: no vertex over 5 mm, most of the face at 5 mm
    # Each vertex's own moved copy is 5 mm away, so nothing measures more. Where the face curves inwards (eye
    # sockets, nostrils, lips), the moved surface folds closer than 5 mm, so the median depends on the head:
    # 4.61 to 4.92 mm on four MetaHuman heads (on one, a brute-force point-to-triangle distance agrees within 0.0001 mm).
    normals = np.zeros(len(same.data.vertices) * 3, np.float32)
    same.data.vertices.foreach_get("normal", normals)
    moved = mesh_from("ref_5mm", basis + 0.005 * normals.reshape(-1, 3), head)
    st.fit_reference = moved
    run()
    rep5 = report()
    check("a copy moved 5 mm along its normals: at most 5 mm, the 90th percentile at 5 mm, the median 4 to 5 mm",
          rep5["max_mm"] < 5.01 and abs(rep5["p90_mm"] - 5.0) < 0.01 and 4.0 < rep5["median_mm"] <= rep5["p90_mm"],
          rep5)

    # --- scaled ×1.1 together with the armature: the same vertices, distances ×1.1
    scale = Matrix.Scale(1.1, 4)
    arm.matrix_world = scale @ arm.matrix_world
    moved.matrix_world = scale @ moved.matrix_world
    bpy.context.view_layer.update()
    run()
    rep11 = report()
    check("scaled ×1.1 with the armature: the same vertices measured, 1.1 times as far",
          rep11["count"] == rep5["count"] and abs(rep11["median_mm"] / rep5["median_mm"] - 1.1) < 0.01, rep11)
    arm.matrix_world = scale.inverted() @ arm.matrix_world
    moved.matrix_world = scale.inverted() @ moved.matrix_world
    bpy.context.view_layer.update()

    # --- the head's neutral is measured, not the pose it shows
    head_key = head.data.shape_keys.key_blocks[1] if head.data.shape_keys and len(
        head.data.shape_keys.key_blocks) > 1 else None
    if head_key is not None:
        head_key.value = 1.0
        head.data.update()
    st.fit_reference = same
    run()
    check("a shape key at 1 changes nothing: the Basis is measured", report()["max_mm"] < 1e-3, report())
    if head_key is not None:
        head_key.value = 0.0

    # --- the region as a vertex group
    r = bpy.ops.mfb.expr_fit_region()
    group = head.vertex_groups.get(FR.REGION_GROUP)
    members = np.zeros(len(head.data.vertices), bool)
    for v in head.data.vertices:
        members[v.index] = any(g.group == group.index for g in v.groups) if group else False
    check("Region to Vertex Group holds the face region", r == {"FINISHED"} and np.array_equal(members, region))
    half = np.flatnonzero(region)[::2]
    group.add(half.tolist(), 0.2, "REPLACE")                       # under 0.5: out of the region
    st.fit_reference = moved
    run()
    check("a painted group is what is measured", report()["count"] == int(region.sum()) - len(half)
          and report()["region"] == f"vertex group {FR.REGION_GROUP}", report())
    head.vertex_groups.remove(group)
    run()
    check("without the group, the face region again", report()["count"] == int(region.sum()), report())

    # --- no colours: the attribute goes
    st.fit_colours = False
    run()
    check("Colour the Head off: the colour attribute is removed", head.data.color_attributes.get(F.COLOUR_ATTR) is None)
    st.fit_colours = True
    run()

    # --- Export to Unreal leaves the colours out (and an FBX would carry them otherwise)
    tri = bpy.data.meshes.new("tri")
    tri.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
    tri.color_attributes.new("c", "FLOAT_COLOR", "POINT")
    tri_obj = bpy.data.objects.new("tri", tri)
    bpy.context.scene.collection.objects.link(tri_obj)
    with bpy.context.temp_override(selected_objects=[tri_obj], active_object=tri_obj):
        bpy.ops.export_scene.fbx(filepath=str(out / "probe.fbx"), use_selection=True)
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=str(out / "probe.fbx"))
    imported = [o for o in set(bpy.data.objects) - before if o.type == "MESH"]
    check("(control: an FBX carries a mesh's colour attribute)", imported and len(imported[0].data.color_attributes))
    bpy.ops.mfb.expr_fit_region()
    export_ue.export_character_fbx(out / "character.fbx", arm, [head])
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=str(out / "character.fbx"))
    imported = [o for o in set(bpy.data.objects) - before if o.type == "MESH"]
    check("Export to Unreal leaves the Fit Report colours and region group out",
          imported and not any(len(o.data.color_attributes) for o in imported)
          and not any(FR.REGION_GROUP in o.vertex_groups for o in imported)
          and head.data.color_attributes.get(F.COLOUR_ATTR) is not None,
          [(len(o.data.color_attributes), len(o.vertex_groups)) for o in imported])

    # --- the nearest point of the surface, not the nearest vertex: 5 mm above the middle of a 1 m triangle
    big = mesh_from("big", [(-0.5, -0.5, 0.0), (0.5, -0.5, 0.0), (0.0, 0.6, 0.0)], tri_obj)
    tree = FR.reference_tree(bpy.context, big)
    got = FR.distances_mm(tree, [(0.0, 0.0, 0.005)])[0]
    got_cm = FR.distances_mm(tree, [(0.0, 0.0, 0.005)], 0.01)[0]
    check("a point 5 mm above a triangle's inside, its corners over 0.5 m away: 5 mm (0.05 mm at 1 unit = 1 cm)",
          abs(got - 5.0) < 1e-6 and abs(got_cm - 0.05) < 1e-8, f"{got:.6f}, {got_cm:.8f}")

    # --- a linked duplicate of the head, unparented and moved, is a reference like any other
    linked = head.copy()                                    # shares the head's mesh
    bpy.context.scene.collection.objects.link(linked)
    linked.parent = None
    linked.matrix_world = Matrix.Translation((0.0, -0.005, 0.0)) @ head.matrix_world
    st.fit_reference = linked
    r = run()
    check("a linked duplicate of the head, moved 5 mm, is measured", r == {"FINISHED"}
          and 0.5 < report()["median_mm"] <= 5.0001, report())
    bpy.data.objects.remove(linked)

    # --- a duplicate head still parented to the rig: refused, nothing measured or painted
    st.fit_reference = moved
    run()
    kept = report()
    dup = head.copy()
    bpy.context.scene.collection.objects.link(dup)
    r = run()
    try:
        r2 = bpy.ops.mfb.expr_fit_region()
    except RuntimeError as exc:
        r2 = str(exc)
    check("two LOD 0 heads on the rig: both operators refuse", "LOD 0 head meshes" in str(r)
          and "LOD 0 head meshes" in str(r2) and report() == kept, f"{r} / {r2}")
    bpy.data.objects.remove(dup)

    # --- Edit Mode: refused, the painted group and the last report kept
    bpy.ops.mfb.expr_fit_region()
    head.vertex_groups[FR.REGION_GROUP].add(np.flatnonzero(region)[::3].tolist(), 0.3, "REPLACE")
    painted = group_weights(head)
    run()
    kept = report()
    bpy.context.view_layer.objects.active = head
    bpy.ops.object.mode_set(mode="EDIT")
    entered = head.mode == "EDIT"
    r = run()
    try:
        r2 = bpy.ops.mfb.expr_fit_region()
    except RuntimeError as exc:
        r2 = str(exc)
    bpy.ops.object.mode_set(mode="OBJECT")
    check("in Edit Mode both operators refuse, and the painted group and the last report stay",
          entered and "Edit Mode" in str(r) and "Edit Mode" in str(r2) and group_weights(head) == painted
          and report() == kept,
          f"{r} / {r2}")
    head.vertex_groups.remove(head.vertex_groups[FR.REGION_GROUP])

    # --- a colour attribute of the user's under the same name: kept, by the report and by Export to Unreal
    st.fit_colours = False
    run()
    head.data.color_attributes.new(F.COLOUR_ATTR, "BYTE_COLOR", "CORNER")
    st.fit_colours = True
    run()
    made = head.data.get(F.PROP_COLOURS)
    names = sorted(a.name for a in head.data.color_attributes)
    check("a colour attribute of the user's named MFB Fit Distance stays; the report makes its own",
          made and made != F.COLOUR_ATTR and names == sorted([F.COLOUR_ATTR, made]), names)
    export_ue.export_character_fbx(out / "character_own.fbx", arm, [head])
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=str(out / "character_own.fbx"))
    imported = [o for o in set(bpy.data.objects) - before if o.type == "MESH"]
    check("Export to Unreal keeps the user's colours and leaves the report's out",
          imported and [len(o.data.color_attributes) for o in imported] == [1],
          [len(o.data.color_attributes) for o in imported])
    st.fit_colours = False
    run()
    check("Colour the Head off removes only the report's", [a.name for a in head.data.color_attributes]
          == [F.COLOUR_ATTR] and head.data.color_attributes[0].domain == "CORNER")
    head.data.color_attributes.remove(head.data.color_attributes[F.COLOUR_ATTR])

    # --- the report's layer deleted by hand, and a layer of the user's made under its name: kept
    st.fit_colours = True
    st.fit_reference = moved
    run()
    made = head.data[F.PROP_COLOURS]
    head.data.color_attributes.remove(head.data.color_attributes[made])
    head.data.color_attributes.new(made, "BYTE_COLOR", "CORNER")
    export_ue.export_character_fbx(out / "character_reused.fbx", arm, [head])
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=str(out / "character_reused.fbx"))
    imported = [o for o in set(bpy.data.objects) - before if o.type == "MESH"]
    st.fit_colours = False
    run()
    check("a user's layer made under the name of the report's deleted one: export and Colour the Head off keep it",
          [len(o.data.color_attributes) for o in imported] == [1]
          and [a.name for a in head.data.color_attributes] == [made]
          and F.PROP_COLOURS not in head.data, [a.name for a in head.data.color_attributes])
    head.data.color_attributes.remove(head.data.color_attributes[made])

    # --- the same, with a layer of the same kind (point, float colour) but other colours: kept too
    st.fit_colours = True
    run()
    made = head.data[F.PROP_COLOURS]
    head.data.color_attributes.remove(head.data.color_attributes[made])
    same_kind = head.data.color_attributes.new(made, "FLOAT_COLOR", "POINT")
    same_kind.data.foreach_set("color", np.full(len(head.data.vertices) * 4, 0.5, np.float32))
    export_ue.export_character_fbx(out / "character_same_kind.fbx", arm, [head])
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=str(out / "character_same_kind.fbx"))
    imported = [o for o in set(bpy.data.objects) - before if o.type == "MESH"]
    st.fit_colours = False
    run()
    check("a user's point float layer made under the deleted one's name: export and Colour the Head off keep it",
          [len(o.data.color_attributes) for o in imported] == [1]
          and [a.name for a in head.data.color_attributes] == [made], [a.name for a in head.data.color_attributes])
    head.data.color_attributes.remove(head.data.color_attributes[made])
    st.fit_colours = True
    run()

    # --- a reference with a modifier: measured as it shows; its collection excluded: refused
    shown = mesh_from("ref_displaced", basis, head)
    disp = shown.modifiers.new("d", "DISPLACE")
    disp.direction, disp.mid_level, disp.strength = "NORMAL", 0.0, 0.005        # 5 mm along the normals
    coll = bpy.data.collections.new("references")
    bpy.context.scene.collection.children.link(coll)
    bpy.context.scene.collection.objects.unlink(shown)
    coll.objects.link(shown)
    st.fit_reference = shown
    r = run()
    shown_rep = report()
    check("a reference with a Displace modifier of 5 mm: measured as it shows",
          r == {"FINISHED"} and abs(shown_rep["median_mm"] - rep5["median_mm"]) < 0.05, shown_rep)
    bpy.context.view_layer.layer_collection.children[coll.name].exclude = True
    r = run()
    check("its collection excluded from the view layer: refused, the last report kept",
          "view layer" in str(r) and report() == shown_rep, r)
    bpy.context.view_layer.layer_collection.children[coll.name].exclude = False
    shown.hide_viewport = True                               # Disable in Viewports: in the view layer, not evaluated
    r = run()
    check("a reference disabled in viewports: refused, and the message says so",
          "Disable in Viewports" in str(r) and report() == shown_rep, r)
    shown.hide_viewport = False

    # --- the head's collection excluded, then its armature moved: refused (its placement would be stale)
    st.fit_reference = moved
    run()
    kept = report()
    layer_name = head.data[F.PROP_COLOURS]
    layer_sum = F.colours_digest(head.data.color_attributes[layer_name])
    head_layer = layer_of(head.users_collection[0])
    head_layer.exclude = True
    arm.location.x += 0.1
    bpy.context.view_layer.update()
    r = run()
    check("the head's collection excluded and its rig moved: refused, the last report and colours kept",
          "isn't in the view layer" in str(r) and report() == kept and head.data.get(F.PROP_COLOURS) == layer_name
          and layer_name in head.data.color_attributes
          and F.colours_digest(head.data.color_attributes[layer_name]) == layer_sum, r)
    head_layer.exclude = False
    arm.location.x -= 0.1
    bpy.context.view_layer.update()
    run()

    # --- the report is saved with the file
    bpy.ops.wm.save_mainfile()
    bpy.ops.wm.open_mainfile(filepath=str(out / "fit_test.blend"))
    arm2 = next(o for o in bpy.data.objects if o.type == "ARMATURE" and FR.PROP_REPORT in o)
    check("the report is stored on the armature and saved with the file",
          dict(arm2[FR.PROP_REPORT])["count"] == int(region.sum()))

    # --- a character assembled in centimetres reports the same mm
    reset_scene()
    res = assemble(AssembleOptions(head_dna=head_path, name="C", materials=False, metres=False))
    arm = res["armatures"]["head"]
    st = bpy.context.scene.mfb_expr
    st.armature = arm
    head_cm = XU._head_mesh(arm)
    st.fit_reference = offset_copy("ref_5mm_cm", head_cm, 0.5)          # 0.5 cm
    run()
    check("assembled in centimetres, 5 mm along the normals: the same mm as in metres",
          abs(bpy.context.scene.unit_settings.scale_length - 0.01) < 1e-6
          and abs(report()["median_mm"] - rep5["median_mm"]) < 0.01 and abs(report()["max_mm"] - 5.0) < 0.01,
          f"{report()['median_mm']:.4f} / {rep5['median_mm']:.4f}")
except Exception:
    traceback.print_exc()
    results.append(False)

print(f"{sum(results)}/{len(results)} checks passed")
sys.stdout.flush()
os._exit(0 if all(results) else 1)
