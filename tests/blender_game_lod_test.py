"""Headless test of the game LOD preview in the Expression Editor.

blender -b --factory-startup --python tests/blender_game_lod_test.py -- <head_with_blendshapes.dna> <out_dir>

The head is assembled at LOD 0 only, then shown at game LOD 1:
- RigLogic runs at LOD 1, and the LOD 1 meshes are built, shown, moved by the joints and given the wrinkle map
  weights, while the LOD 0 meshes are hidden and keep their shape weights;
- the panel and the list say what each expression keeps at LOD 1;
- the preview meshes can't be selected (edits on them would be lost) and don't render; joints the game LOD doesn't
  drive are at rest;
- Export to Unreal leaves the preview meshes out; saving and reopening keeps the preview; in a full copy of the
  scene, stopping the copy's preview leaves this scene's, and a copy the user made of one of this scene's preview
  meshes, and one of them moved to another scene, and makes one made in the copied scene an ordinary mesh;
- a copy of the armature made during the preview isn't previewing, stopping it leaves the original's preview, and
  stopping the original first leaves the copy without it, also when the preview's collection was deleted (even with
  only meshes that were on view already, also once they're moved to the copy); with nothing left to say which
  armature previews (the scene it started in and its collection deleted), stopping such a copy leaves the original
  its preview, and the original gives its head the weights it had when it stops;
- the status follows a game LOD change during the preview;
- what the user puts in the preview's collection (a copy of a preview mesh included, which becomes an ordinary mesh,
  as does one moved elsewhere), and a mesh taken out of its parent, are still there after it;
- stopping restores visibility and selection in the view layer the preview started in, even after renaming the mesh
  and the view layer, with a copy of that view layer taking its old name, and leaves a mesh hidden in another view
  layer hidden there; a copy of the view layer made during the preview gets its meshes back too; other view layers
  don't show the preview meshes; stopping works when a selected mesh has left the view layer;
- the Pose Editor ends the preview before editing a head pose (and says so), and before any edit of the head's DNA;
  Add Driven stores the joint as the character's own LOD leaves it; no preview starts while it holds the head, and
  its Export DNA with selected meshes only still writes the head selected before the preview;
- sculpting ends the preview, and a preview hides a sculpt mesh and shows it again, also one made before sculpt
  meshes recorded their character;
- a head assembled at LOD 0 and LOD 1 (LOD 1 in a hidden collection) shows its own LOD 1 meshes, and gets them back
  hidden, even after the collection they were shown through is renamed, or with the head in the scene's own
  collection; one taken out of its own collection during the preview stays in the scene;
- after previewing LOD 0 from rig LOD 2, joints LOD 2 doesn't drive are at rest, and a hand pose on one of them is
  back, also after undoing and redoing the preview, and when the head's DNA file is missing when it stops (as are a
  bone both LODs drive, the head's shape weights and the wrinkle map values of the face root and the armature); a
  bone the armature's body rig drives keeps what that rig gave it, and gets back what it had when the body rig is
  held by the Pose Editor, unless it was adjusted during the preview; a head mesh taken off the armature during the
  preview gets its shape weights back; after undoing another edit, the preview still puts the joints it doesn't drive
  at rest;
- a head shown through a second collection while its own is hidden gets visible preview meshes;
- with two characters, a preview hides its own character's sculpt only, and stopping one leaves the other's; a sculpt
  that doesn't say whose it is stays visible; stopping one preview leaves the meshes of the other, even one linked
  into its collection, and a copy of one of the other's meshes, which becomes an ordinary mesh when the other stops;
  a view layer copied between the two starts gets the first one's meshes back; a head mesh moved to another character
  (one without a face board) during a preview keeps what that character's face rig gives it;
- a head assembled in centimetres gets preview meshes at its own scale;
- a head without a face board says its face rig isn't running until Preview Selected drives it (the preview stays
  on), a hand pose on it survives previews and a Face Rig LOD change, also after its face rig ran once in Raw mode
  (on a bone both LODs drive too), a bone posed during a preview that doesn't run the rig keeps that pose, a bone the
  preview put at rest and that was then turned in quaternion mode keeps that rotation, a bone both the face and a
  held body rig drive keeps an adjustment made during the preview, in Euler or quaternion mode, when neither rig runs
  as it ends (also after the face rig ran again, and after saving and reopening), a linked copy of the head taken off
  the armature leaves the head's weights, a head taken off it gets each shape key's weight back after keys are added
  and moved, a copy of the hidden head made during the preview follows the face rig, a hand pose made after a Face
  Rig LOD change survives the rig, the preview puts at rest joints only LOD 0 drives from a higher Face Rig LOD, a
  hand pose the preview gave back survives the rig running again at its own LOD, the preview puts joints it doesn't
  drive at rest after another edit is undone, a custom property of the user's named like a wrinkle value neither
  keeps the preview from starting nor is changed by it, a head taken off the armature and given another mesh gets its
  own mesh's weights back and leaves the other's, a mesh built for the preview and given a standalone head's mesh
  leaves that head its weights, a head taken off the armature and given a new set of shape keys keeps their weights,
  a head whose wrinkle values the face rig stops writing during the preview gets them back, a linked copy of the
  hidden head made and deleted during the preview leaves the head its weights, wrinkle values the preview gave the
  face root first are taken away again, with the body DNA missing as the preview ends the face rig still runs, and
  the preview starts and stops after face bones are deleted.
- a copy made during the preview of an assembled mesh it brought in renders and selects again after it; a mesh of the
  user's given to a preview mesh as its only user stays, and a preview mesh's own mesh kept by an ordinary object
  becomes the user's; a set of shape keys made anew on an attached head and written during the preview gets back the
  weights it had; a head mesh moved during a preview to a head without a face board that hasn't run gets its weights
  back; with two heads without a face board, a head mesh both previews recorded in turn gets the first one's weights
  back.
- a copy of the character made during the preview with a mesh it brought in: the copied mesh renders and selects
  again when the preview ends; a head mesh copied (Shift+D) during the preview and written then gets the weights the
  head had; stopping a preview leaves the bones of the head its head mesh was moved to as they are; Key Face in Raw
  mode during the preview ends it and keys the wrinkle values of the character's own LOD; a bone posed by hand during
  the preview on a joint only the preview's LOD drives, with the face rig running, keeps that pose when the preview
  ends after saving and reopening.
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
from mfb.blender import expression_ui as XU, game_lod as G, pose_ui, rig  # noqa: E402
from mfb.blender.assemble import AssembleOptions, assemble  # noqa: E402
from mfb.core import expression as X  # noqa: E402
from mfb.core.riglogic import RigLogic  # noqa: E402

head_path, out = sys.argv[sys.argv.index("--") + 1:][:2]
out = Path(out); out.mkdir(parents=True, exist_ok=True)
GAME = 1
results = []


def check(label, cond, detail=""):
    results.append(bool(cond))
    print(f"[{'PASS' if cond else 'FAIL'}] {label}{' - ' + detail if detail else ''}")


class Layout:
    """Stands in for a panel layout: records each label (text, icon, alert)."""

    def __init__(self, log):
        self.__dict__["log"] = log

    def __getattr__(self, name):
        def call(*args, **kw):
            if name == "label":
                self.log.append((kw.get("text", ""), kw.get("icon", ""), bool(self.__dict__.get("alert"))))
            return Layout(self.log)
        return call

    def __setattr__(self, name, value):
        self.__dict__[name] = value


def draw_panel():
    log = []
    XU.MFB_PT_expression.draw(type("P", (), {"layout": Layout(log)})(), bpy.context)
    return log


def draw_row(index):
    log = []
    XU.MFB_UL_expressions.draw_item(None, bpy.context, Layout(log), st, st.expressions[index], 0, st, "expr_index",
                                    index)
    return log


def head_meshes(arm, lod):
    return [o for o in arm.children if o.type == "MESH" and o.data.name.split(".")[0].endswith(f"_lod{lod}_mesh")]


def coords(obj):
    ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    co = np.zeros(len(ev.vertices) * 3, np.float32)
    ev.vertices.foreach_get("co", co)
    return co.reshape(-1, 3)


def shape_values(obj):
    kb = obj.data.shape_keys.key_blocks
    v = np.zeros(len(kb), np.float32)
    kb.foreach_get("value", v)
    return v


def gone_bones(arm, dna, driven_at, not_at) -> list[str]:
    """Bones RigLogic drives at LOD driven_at but not at LOD not_at."""
    names = dna.definition.joint_names
    a, b = RigLogic(dna, driven_at), RigLogic(dna, not_at)
    quat = {j for j, _ in a.quat_inputs}
    return [names[j] for j in np.nonzero(a.driven_joints() & ~b.driven_joints())[0]
            if names[j] not in quat and names[j] in arm.pose.bones]


def off_rest(arm, dna, driven_at, not_at, skip=()):
    """How many bones RigLogic drives at LOD driven_at but not at LOD not_at, and their largest pose offset."""
    gone = [n for n in gone_bones(arm, dna, driven_at, not_at) if n not in skip]
    worst = 0.0
    for n in gone:
        pb = arm.pose.bones.get(n)
        if pb is not None:
            worst = max(worst, *(abs(v) for v in pb.location), *(abs(v) for v in pb.rotation_euler),
                        *(abs(v - 1) for v in pb.scale))
    return len(gone), worst


def size(obj):
    co = np.zeros(len(obj.data.vertices) * 3, np.float32)
    obj.data.vertices.foreach_get("co", co)
    return float(np.ptp(co.reshape(-1, 3), axis=0).max())


def layer_collection(lc, name):
    if lc.name == name:
        return lc
    return next((f for c in lc.children if (f := layer_collection(c, name)) is not None), None)


def toggle(arm, st):
    st.armature = arm
    bpy.ops.mfb.expr_game_lod_preview()


def body_stub(arm, bones):
    """Stand in for a body rig on this armature that drives the given pose bones (its cache entry only)."""
    key = next(k for k, v in rig._runtimes.items() if v is rig.cached_runtime(arm, "head"))
    stub = type("BodyRig", (), {"kind": "body", "wrote": True, "lod": 0, "bone_count": len(arm.pose.bones),
                                "bone_idx": np.array(sorted(bones), np.intp),
                                "driven": np.ones(len(bones), bool)})()
    rig._runtimes[(key[0], "body")] = stub
    return (key[0], "body")


class BodyRig:
    """Stands in for the body rig of a combined skeleton driving one bone: when it runs, it writes `value`; held by
    the Pose Editor, it writes nothing."""

    def __init__(self, arm, bone, value, held=False):
        self.arm, self.bone, self.value, self.held = arm, bone, value, held
        self.real = rig.update_body

    def __enter__(self):
        self.key = body_stub(self.arm, {self.arm.pose.bones.find(self.bone)})
        rig.update_body = self.update
        return self

    def update(self, a, force=False):
        if a != self.arm:
            return self.real(a, force)
        if not self.held:
            a.pose.bones[self.bone].rotation_euler = (self.value, 0.0, 0.0)
        return not self.held

    def __exit__(self, *exc):
        rig.update_body = self.real
        rig._runtimes.pop(self.key, None)


def fcurves(obj):
    """The F-curves of an object's action (a layered action keeps them in the channel bag of its slot)."""
    ad = obj.animation_data
    if ad is None or ad.action is None:
        return []
    if hasattr(ad.action, "fcurves"):
        return list(ad.action.fcurves)
    from bpy_extras import anim_utils
    bag = anim_utils.action_get_channelbag_for_slot(ad.action, ad.action_slot)
    return list(bag.fcurves) if bag is not None else []


def exists(obj) -> bool:
    """Whether an object is still in the file (False for one Blender removed)."""
    try:
        return obj.name in bpy.data.objects
    except ReferenceError:
        return False


def driven_at(arm, dna, lods, skip=()) -> str:
    """A pose bone RigLogic drives at every LOD in lods (not a driver joint, nor one in skip)."""
    rls = [RigLogic(dna, lod) for lod in lods]
    quat = {j for j, _ in rls[0].quat_inputs}
    names = dna.definition.joint_names
    return next(names[j] for j in np.nonzero(np.logical_and.reduce([rl.driven_joints() for rl in rls]))[0]
                if names[j] in arm.pose.bones and names[j] not in quat and names[j] not in skip)


def refused(op) -> bool:
    try:
        return op() == {"CANCELLED"}
    except RuntimeError:                    # an operator reporting an error raises in a script
        return True


def setup(name, **kw):
    reset_scene()
    res = assemble(AssembleOptions(head_dna=head_path, name=name, materials=False, **kw))
    arm = res["armatures"]["head"]
    st = bpy.context.scene.mfb_expr
    st.armature = arm
    bpy.ops.mfb.expr_refresh()
    st.game_lod = GAME
    return arm, st


def pose(arm, control):
    XU._set_raw(arm, {rig.raw_attr_name(dna.definition.raw_control_names[control]): 1.0})


try:
    reset_scene()
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "game_lod_test.blend"))
    mfb.register()
    res = assemble(AssembleOptions(head_dna=head_path, name="X", materials=False))
    arm = res["armatures"]["head"]
    st = bpy.context.scene.mfb_expr
    st.armature = arm
    bpy.ops.mfb.expr_refresh()
    dna = pose_ui.working_dna(arm, "head")
    n_lods = dna.descriptor.lod_count
    top, low = X.lod_reach(dna, 0), X.lod_reach(dna, GAME)
    graph = X.expression_graph(dna)
    # an expression whose shape the game LOD drops while its joints still move the face there
    smile = max((c for c, e in graph.items() if not e.is_psd and top.shapes[c] and not low.shapes[c] and low.joints[c]),
                key=lambda c: low.joints[c], default=None)
    head0 = XU._head_mesh(arm)
    head0["mfb_wrinkles"] = True            # as the skin material sets it: the rig writes wm_* to such meshes
    wanted = {dna.definition.mesh_names[int(m)] for m in dna.definition.lod_meshes.for_lod(GAME)}

    # --- game LOD setting, clamped to the DNA's LODs
    st.game_lod = 99
    check("game LOD is clamped to the head's LODs", G.game_lod(arm) == n_lods - 1, str(G.game_lod(arm)))
    st.game_lod = GAME
    check("game LOD is stored on the armature", arm.get(G.PROP_GAME_LOD) == GAME)

    # --- before the preview: LOD 0, as sculpted
    if smile is not None:
        st.expr_index = [e.control for e in st.expressions].index(smile)
        pose(arm, smile)
        before = shape_values(head0)
        check(f"without the preview, {graph[smile].name} drives a shape (LOD 0)", before.max() > 0.5,
              f"max weight {before.max():.2f}")
        n_gone, worst = off_rest(arm, dna, 0, GAME)
        check(f"without the preview, {graph[smile].name} moves joints LOD {GAME} doesn't drive", worst > 1e-3,
              f"{n_gone} such joints, largest offset {worst:.3f}")
    head0.select_set(True)

    # --- preview on
    bpy.ops.mfb.expr_game_lod_preview()
    check("preview is on", G.previewing(arm) and G.preview_lod(arm) == GAME)
    check("face RigLogic runs at the game LOD", rig.runtime(arm, "head").lod == GAME, str(rig.runtime(arm, "head").lod))
    check("Face Rig LOD setting is left as it was", int(arm.get(rig.PROP_LOD, 0)) == 0)
    built = [o for o in arm.children if o.get(G.PROP_BUILT)]
    check("the game LOD's meshes are built", {o.data.name.split(".")[0] for o in built} == wanted,
          f"{len(built)} built, {len(wanted)} in LOD {GAME}")
    check("they are shown, the LOD 0 meshes hidden", all(o.visible_get() for o in built)
          and not any(o.visible_get() for o in head_meshes(arm, 0)))
    check("preview meshes can't be selected and don't render", built and all(o.hide_select and o.hide_render
                                                                             for o in built))
    n_gone, worst = off_rest(arm, dna, 0, GAME)
    check(f"in the preview, joints LOD {GAME} doesn't drive are at rest", worst < 1e-6,
          f"{n_gone} joints, largest offset {worst:.4f}")
    head1 = next((o for o in built if o.data.name.split(".")[0] == f"head_lod{GAME}_mesh"), None)
    check("the game LOD head gets the wrinkle map weights", head1 is not None and head1.get("mfb_wrinkles")
          and any(k.startswith("wm_") for k in head1.keys()))
    if smile is not None:
        pose(arm, smile)
        got = shape_values(head0)
        check("the LOD 0 head the preview hides keeps its shape weights", np.allclose(got, before, atol=1e-6),
              f"max weight {got.max():.2f}, {before.max():.2f} before")
        if head1 is not None and head1.data.shape_keys:
            rl = RigLogic(dna, GAME)
            x = np.zeros(rl.raw_count, np.float32); x[smile] = 1.0
            kmap = rig.runtime(arm, "head").key_map(head1)
            want = np.where(kmap >= 0, rl.evaluate_raw(x).blend_shapes[kmap], 0.0)
            check(f"in the preview, the LOD {GAME} head's shape weights are RigLogic's at LOD {GAME}",
                  np.allclose(shape_values(head1), want, atol=1e-6))
        rest = coords(head1)
        XU._set_raw(arm, {})
        moved = np.abs(rest - coords(head1)).max() * 1000
        check(f"in the preview, {graph[smile].name}'s joints move the LOD {GAME} face", moved > 1.0, f"{moved:.1f} mm")

    # --- what the panel and the list say
    st.mode = "EXPRESSION"
    labels = draw_panel()
    texts = [t for t, _, _ in labels]
    summary = f"Shapes: {low.shapes_total} of {top.shapes_total}"
    check("panel shows what the game LOD keeps", summary in texts and
          f"Joints: {low.joints_total} of {top.joints_total}" in texts, summary)
    check("a LOD without shapes is shown in red", any(t == summary and alert for t, _, alert in labels)
          == (top.shapes_total > 0 and low.shapes_total == 0))
    if smile is not None:
        check(f"panel shows {graph[smile].name} at LOD {GAME}", f"Joints: {low.joints[smile]} of {top.joints[smile]}"
              in texts and f"Shapes: 0 of {top.shapes[smile]}" in texts)
        check("sculpt box warns that a sculpt won't show at the game LOD",
              any(icon == "ERROR" for _, icon, _ in labels))
    psd = next((i for i, e in enumerate(st.expressions) if e.is_psd and XU._moves(top, e.control)), None)
    if psd is not None:
        keep_index = st.expr_index
        st.expr_index = psd
        texts_psd = [t for t, _, _ in draw_panel()]
        check("for a corrective, the panel speaks of its own correction",
              any("own correction" in t for t in texts_psd), st.expressions[psd].name)
        st.expr_index = keep_index
    kept = next(i for i, e in enumerate(st.expressions) if low.joints[e.control])
    check("list marks no expression that still moves", not any(icon == "HIDE_ON" for _, icon, _ in draw_row(kept)))
    for lod in range(GAME, n_lods):                 # the first LOD where an expression stops moving the face
        r = X.lod_reach(dna, lod)
        lost = next((i for i, e in enumerate(st.expressions) if top.shapes[e.control] + top.joints[e.control]
                     + top.maps[e.control] and not (r.shapes[e.control] + r.joints[e.control] + r.maps[e.control])),
                    None)
        if lost is not None:
            arm[G.PROP_GAME_LOD] = lod
            check(f"list marks an expression that moves nothing at LOD {lod}",
                  any(icon == "HIDE_ON" for _, icon, _ in draw_row(lost)), st.expressions[lost].name)
            arm[G.PROP_GAME_LOD] = GAME
            break

    # --- game LOD changed during the preview
    if n_lods > GAME + 1:
        st.game_lod = GAME + 1
        names = {o.data.name.split(".")[0] for o in arm.children if o.get(G.PROP_BUILT)}
        check("changing the game LOD moves the preview", rig.runtime(arm, "head").lod == GAME + 1 and names ==
              {dna.definition.mesh_names[int(m)] for m in dna.definition.lod_meshes.for_lod(GAME + 1)})
        check("the status follows it", f"LOD {GAME + 1}" in st.status, st.status)
        st.game_lod = GAME

    # --- Export to Unreal leaves the preview meshes out
    exp = out / "export"
    r = bpy.ops.mfb.export_unreal(directory=str(exp), armature=arm.name, dna=False, animation=False)
    fbx = next(exp.glob("*.fbx"), None)
    data = fbx.read_bytes() if fbx else b""
    check("Export to Unreal leaves the preview meshes out", r == {"FINISHED"} and b"head_lod0_mesh" in data
          and f"head_lod{GAME}_mesh".encode() not in data)

    # --- saving and reopening keeps the preview (not in a visible run: its window and timer live in this file)
    if bpy.app.background:
        arm_name = arm.name
        bpy.ops.wm.save_mainfile()
        bpy.ops.wm.open_mainfile(filepath=str(out / "game_lod_test.blend"))
        arm = bpy.data.objects[arm_name]
        st = bpy.context.scene.mfb_expr
        check("reopened: the preview is still on", G.previewing(arm) and rig.runtime(arm, "head").lod == GAME)

    # --- a full copy of the scene previews there on its own: stopping it there leaves this scene's preview
    scene = bpy.context.scene
    bpy.ops.scene.new(type="FULL_COPY")
    copied = next(s for s in bpy.data.scenes if s != scene)
    twin_arm = next(o for o in copied.objects if o.type == "ARMATURE" and o.get("mfb_head_dna"))
    both = G.previewing(twin_arm) and G.previewing(arm)
    user_copy = next(o for o in arm.children if o.get(G.PROP_BUILT)).copy()     # the user's, in this scene
    scene.collection.objects.link(user_copy)
    there_copy = next(o for o in twin_arm.children if o.get(G.PROP_BUILT)).copy()   # and one in the copied scene
    copied.collection.objects.link(there_copy)
    staging = bpy.data.scenes.new("staging")            # one of this scene's preview meshes, moved to another scene
    moved = next(o for o in arm.children if o.get(G.PROP_BUILT) and o != user_copy)
    moved_from = list(moved.users_collection)
    staging.collection.objects.link(moved)
    for c in moved_from:
        c.objects.unlink(moved)
    G.stop(twin_arm)
    hidden_there = [o for o in copied.objects if o.parent == twin_arm and not o.visible_get(view_layer=copied
                                                                                             .view_layers[0])]
    if bpy.context.window is not None:
        bpy.context.window.scene = scene
    check("in a full copy of the scene, stopping its preview leaves this scene's",
          both and not G.previewing(twin_arm) and G.previewing(arm) and "pose" in arm[rig.PROP_LOD_PREVIEW]
          and bpy.context.scene == scene, f"{len(hidden_there)} meshes still hidden in the copy")
    check("and leaves a copy the user made of one of this scene's preview meshes as it is",
          user_copy.get(G.PROP_BUILT) and user_copy.hide_render and user_copy.hide_select)
    check("and makes one the user made in the copied scene an ordinary mesh",
          not there_copy.get(G.PROP_BUILT) and not there_copy.hide_render and not there_copy.hide_select)
    check("and leaves one of this scene's preview meshes moved to another scene as it is",
          moved.get(G.PROP_BUILT) and moved.hide_render and moved.hide_select)
    for c in moved_from:
        c.objects.link(moved)
    bpy.data.scenes.remove(staging)
    bpy.data.objects.remove(user_copy)
    for o in [o for o in copied.objects if o.name not in scene.objects]:
        me = o.data if o.type == "MESH" else None
        bpy.data.objects.remove(o)
        if me is not None and me.users == 0:
            bpy.data.meshes.remove(me)
    bpy.data.scenes.remove(copied)

    # --- a copy of the armature made during the preview carries its state, but isn't previewing
    dup = arm.copy()
    bpy.context.scene.collection.objects.link(dup)
    check("a copy of the armature made during the preview isn't previewing, its rig at its own LOD",
          not G.previewing(dup) and rig.rig_lod(dup, "head") == 0)
    G.stop(dup)
    check("stopping the copy leaves the original's preview",
          G.previewing(arm) and any(o.get(G.PROP_BUILT) and o.visible_get() for o in arm.children))
    bpy.data.objects.remove(dup)

    # --- a mesh the preview hid, taken out of its parent during the preview
    loose = next(o for o in head_meshes(arm, 0) if o != head0 and not o.visible_get())
    loose_inverse = loose.matrix_parent_inverse.copy()
    loose.parent = None

    # --- what the user puts in the preview's collection stays in the scene when it ends
    scene = bpy.context.scene
    via = next(c for c in scene.collection.children if any(o.get(G.PROP_BUILT) for o in c.objects))
    made = bpy.data.objects.new("made during the preview", None)
    via.objects.link(made)
    moved = bpy.data.objects.new("moved into the preview", None)
    scene.collection.objects.link(moved)
    scene.collection.objects.unlink(moved)
    via.objects.link(moved)
    kept = bpy.data.collections.new("put in the preview")
    via.children.link(kept)
    twin = next(o for o in arm.children if o.get(G.PROP_BUILT)).copy()     # a preview mesh copied by the user
    via.objects.link(twin)
    twin2 = twin.copy()                                                    # and one moved to another collection
    scene.collection.objects.link(twin2)
    dup2 = arm.copy()                                                      # a copy of the armature, left alone
    scene.collection.objects.link(dup2)

    # --- stopping puts everything back
    G.stop(arm)
    check("objects and collections put in the preview's collection are still in the scene",
          made.name in scene.objects and moved.name in scene.objects
          and scene.collection.children.get(kept.name) is not None)
    check("a copy of a preview mesh stays, as an ordinary mesh, also one moved out of the preview's collection",
          all(exists(o) and o.name in scene.objects and G.PROP_BUILT not in o and not o.hide_select
              and not o.hide_render for o in (twin, twin2)))
    check("stopping the original first leaves its copy without the preview",
          rig.PROP_LOD_PREVIEW not in dup2 and not G.previewing(dup2) and rig.rig_lod(dup2, "head") == 0)
    twin_mesh = twin.data if exists(twin) else None
    for o in (made, moved, twin, twin2, dup2):
        if exists(o):
            bpy.data.objects.remove(o)
    if twin_mesh is not None and twin_mesh.users == 0:
        bpy.data.meshes.remove(twin_mesh)
    bpy.data.collections.remove(kept)
    check("a mesh the preview hid is shown again after being taken out of its parent",
          loose.visible_get() and G.PROP_HIDDEN not in loose)
    loose.parent = arm
    loose.matrix_parent_inverse = loose_inverse
    check("stopping removes the preview meshes", not any(o.get(G.PROP_BUILT) for o in bpy.data.objects)
          and not any(m.name.split(".")[0] in wanted for m in bpy.data.meshes))
    head0 = XU._head_mesh(arm)
    check("stopping shows LOD 0 again", all(o.visible_get() for o in head_meshes(arm, 0)))
    check("RigLogic back at the Face Rig LOD", rig.runtime(arm, "head").lod == 0)
    check("stopping selects again what the preview hid", head0.select_get())
    if smile is not None:
        pose(arm, smile)
        check(f"after the preview, {graph[smile].name} drives its shape again", shape_values(head0).max() > 0.5)

    # --- stopping from another view layer, after renaming a hidden mesh
    layer = bpy.context.view_layer
    other = bpy.context.scene.view_layers.new("Other")
    head0.hide_set(True, view_layer=other)              # hidden there by the user
    # Copy Settings copies a view layer's custom properties (and its hidden objects): a copy made before
    copied_before = bpy.context.scene.view_layers.new("Copied before")
    copied_before[G.PROP_LAYER_ID] = layer.get(G.PROP_LAYER_ID, "")
    bpy.ops.mfb.expr_game_lod_preview()
    copied = bpy.context.scene.view_layers.new("Copied during")    # and one made during the preview
    copied[G.PROP_LAYER_ID] = layer[G.PROP_LAYER_ID]
    head0.hide_set(True, view_layer=copied)
    built = [o for o in arm.children if o.get(G.PROP_BUILT)]
    check("another view layer doesn't show the preview meshes",
          built and not any(o.visible_get(view_layer=other) for o in built))
    old_name, old_layer = head0.name, layer.name
    head0.name = "renamed_during_preview"
    layer.name = "renamed layer"
    copied_before.name = old_layer                      # the copy takes the old name
    with bpy.context.temp_override(view_layer=other):
        G.stop(arm)
    check("stopping from another view layer restores the one the preview started in, after renaming both",
          head0.visible_get(view_layer=layer)
          and all(o.visible_get(view_layer=other) for o in head_meshes(arm, 0) if o != head0))
    check("and leaves the mesh the user hid in the other view layer hidden there",
          not head0.visible_get(view_layer=other))
    check("a copy of the view layer made during the preview gets the mesh back", head0.visible_get(view_layer=copied))
    for vl in (copied, copied_before):
        bpy.context.scene.view_layers.remove(vl)
    head0.hide_set(False, view_layer=other)
    head0.name, layer.name = old_name, old_layer
    bpy.context.scene.view_layers.remove(other)

    # --- stopping after a selected mesh the preview hid has left the view layer
    head0.select_set(True)
    bpy.ops.mfb.expr_game_lod_preview()
    own = layer_collection(bpy.context.view_layer.layer_collection, head0.users_collection[0].name)
    own.exclude = True
    try:
        G.stop(arm)
        error = ""
    except Exception as exc:
        error = repr(exc)
    check("stopping works when a selected mesh the preview hid has left the view layer",
          not error and not G.previewing(arm) and not any(o.get(G.PROP_BUILT) for o in bpy.data.objects), error)
    own.exclude = False

    # --- the preview's collection deleted by hand, with copies of the armature around
    bpy.ops.mfb.expr_game_lod_preview()
    dup3, dup4 = arm.copy(), arm.copy()
    for o in (dup3, dup4):
        bpy.context.scene.collection.objects.link(o)
    bpy.data.collections.remove(next(c for c in bpy.data.collections if c.get(rig.PROP_PREVIEW_OWNER) == arm))
    check("with the preview's collection deleted, a copy of the armature isn't previewing, the original is",
          not G.previewing(dup3) and rig.rig_lod(dup3, "head") == 0 and G.previewing(arm))
    G.stop(dup3)
    G.stop(arm)
    check("and stopping gives the original its meshes back", not G.previewing(arm)
          and all(o.visible_get() for o in head_meshes(arm, 0)) and not any(o.get(G.PROP_BUILT)
                                                                          for o in bpy.data.objects))
    check("and leaves no preview to the other copy", not G.previewing(dup4) and rig.rig_lod(dup4, "head") == 0
          and rig.PROP_LOD_PREVIEW not in dup4)
    for o in (dup3, dup4):
        bpy.data.objects.remove(o)

    # --- the Pose Editor and the preview
    bpy.ops.mfb.expr_game_lod_preview()
    ps = bpy.context.scene.mfb_pose
    ps.armature, ps.kind = arm, "head"
    bpy.ops.mfb.pose_unpack()
    r = bpy.ops.mfb.pose_edit()
    check("Pose Editor Edit Selected ends the preview first", r == {"FINISHED"} and not G.previewing(arm)
          and rig.rig_lod(arm, "head") == 0)
    check("the Expression Editor's status says the preview is off", "off" in st.status, st.status)
    check("no preview while the Pose Editor holds the head",
          refused(bpy.ops.mfb.expr_game_lod_preview) and not G.previewing(arm))
    bpy.ops.mfb.pose_finish()
    head0.select_set(True)
    bpy.ops.mfb.expr_game_lod_preview()
    ps.export_path = str(out / "geometry.dna")
    bpy.ops.mfb.pose_export(geometry=True, selected_geometry=True)
    wrote = next((i.text for i in reversed(ps.log) if i.text.startswith("Wrote ")), "")
    check("Pose Editor Export DNA of the selected meshes ends the preview and writes the head selected before it",
          not G.previewing(arm) and wrote and int(wrote.split()[1]) >= 1, wrote)
    bpy.ops.mfb.expr_game_lod_preview()
    pose_ui.commit(bpy.context, "an edit of the head's DNA")
    check("any Pose Editor edit of the head's DNA ends the preview first",
          not G.previewing(arm) and rig.rig_lod(arm, "head") == 0)
    if smile is not None:
        pose(arm, smile)                                # the face rig runs at LOD 0
        wdna = pose_ui.working_dna(arm, "head")
        names = wdna.definition.joint_names
        moved = [n for n in gone_bones(arm, wdna, 0, GAME)
                 if np.abs(pose_ui.bone_delta(arm, "head", n)).max() > 1e-3]
        pick = next(((i, n) for i, p in enumerate(ps.poses) for n in moved
                     if names.index(n) not in pose_ui.E.joint_column(wdna, pose_ui.E.pose_control(wdna, p.index))),
                    None)
        if pick is None:
            check("a head pose that doesn't drive a joint the game LOD drops", False, f"{len(moved)} joints moved")
        else:
            i, n = pick
            want = pose_ui.bone_delta(arm, "head", n)
            ps.pose_index = i
            bpy.ops.mfb.expr_game_lod_preview()
            pb = arm.pose.bones[n]
            rested = max(abs(v) for v in (*pb.location, *pb.rotation_euler))
            for b in arm.pose.bones:
                if hasattr(b, "select"):
                    b.select = b.name == n
                else:
                    b.bone.select = b.name == n
            r = bpy.ops.mfb.pose_driven(add=True)
            wdna = pose_ui.working_dna(arm, "head")
            got = pose_ui.E.joint_column(wdna, pose_ui.E.pose_control(wdna, ps.poses[i].index)).get(names.index(n))
            check("Add Driven during the preview ends it, and stores the joint as the character's own LOD leaves it",
                  r == {"FINISHED"} and not G.previewing(arm) and rested < 1e-6 and got is not None
                  and np.allclose(got, want, atol=1e-4),
                  f"{n}: {None if got is None else np.round(got[3:6], 3)}, {np.round(want[3:6], 3)} wanted")
            bpy.ops.mfb.pose_driven(add=False)
            if hasattr(pb, "select"):
                pb.select = False
            else:
                pb.bone.select = False

    # --- sculpting ends the preview
    bpy.ops.mfb.expr_refresh()
    bpy.ops.mfb.expr_game_lod_preview()
    st.mode = "EXPRESSION"
    bpy.ops.mfb.expr_sculpt()
    sculpt = next((o for o in bpy.context.scene.objects if "mfb_sculpt_for" in o), None)
    check("Sculpt Expression ends the preview and sculpts on LOD 0", sculpt is not None and not G.previewing(arm)
          and rig.runtime(arm, "head").lod == 0 and not any(o.get(G.PROP_BUILT) for o in bpy.data.objects))
    if sculpt is not None:
        bpy.ops.mfb.expr_game_lod_preview()
        check("the preview hides the sculpt mesh", G.previewing(arm) and not sculpt.visible_get())
        bpy.ops.mfb.expr_game_lod_preview()
        check("preview off: the sculpt mesh is back, the head still hidden for sculpting",
              sculpt.visible_get() and not XU._head_mesh(arm).visible_get())
        del sculpt[G.SCULPT_RIG]                        # as sculpt meshes were made before they recorded it
        bpy.ops.mfb.expr_game_lod_preview()
        hidden = not sculpt.visible_get()
        bpy.ops.mfb.expr_game_lod_preview()
        check("with one head in the file, a sculpt that doesn't say whose it is is hidden, then back",
              hidden and sculpt.visible_get())
        bpy.data.objects.remove(sculpt)
        XU._head_mesh(arm).hide_set(False)

    # --- LOD 1 assembled too, in a hidden collection
    arm, st = setup("Y", lods={0, GAME})
    assembled = [o.name for o in head_meshes(arm, GAME)]
    check("assembled LOD 1 starts hidden", assembled and not any(bpy.data.objects[n].visible_get() for n in assembled))
    home = {n: {c.name for c in bpy.data.objects[n].users_collection} for n in assembled}
    bpy.ops.mfb.expr_game_lod_preview()
    shown = [o for o in arm.children if o.type == "MESH" and o.visible_get()]
    check("preview shows LOD 1 even from a hidden collection",
          {o.data.name.split(".")[0] for o in shown} == wanted, f"{len(shown)} shown")
    check("it shows the assembled LOD 1 meshes themselves, builds none",
          {o.name for o in shown} == set(assembled) and not any(o.get(G.PROP_BUILT) for o in arm.children))
    check("they can't be selected and don't render during the preview",
          all(bpy.data.objects[n].hide_select and bpy.data.objects[n].hide_render for n in assembled))
    shown_copy = bpy.data.objects[assembled[0]].copy()  # a copy of one, kept in a collection of the user's
    bpy.context.scene.collection.objects.link(shown_copy)
    for c in {c for n in assembled for c in bpy.data.objects[n].users_collection if c.name not in home[n]}:
        c.name = f"{c.name} renamed"
    bpy.ops.mfb.expr_game_lod_preview()
    check("preview off, after renaming the collection they were shown through: still hidden",
          all(n in bpy.data.objects for n in assembled)
          and not any(bpy.data.objects[n].visible_get() for n in assembled)
          and all(o.visible_get() for o in head_meshes(arm, 0)))
    check("preview off: they are back in their own collection only, selectable and rendered",
          all(len(bpy.data.objects[n].users_collection) == 1 and not bpy.data.objects[n].hide_select
              and not bpy.data.objects[n].hide_render for n in assembled))
    check("a copy made of one during the preview renders and selects again",
          not shown_copy.hide_render and not shown_copy.hide_select and G.PROP_SHOWN not in shown_copy)
    bpy.data.objects.remove(shown_copy)
    bpy.ops.mfb.expr_game_lod_preview()                 # the character copied with a mesh the preview brought in
    dup_arm = arm.copy()
    bpy.context.scene.collection.objects.link(dup_arm)
    dup_mesh = bpy.data.objects[assembled[0]].copy()
    dup_mesh.parent = dup_arm
    bpy.context.scene.collection.objects.link(dup_mesh)
    dup_mesh[G.PROP_SHOWN]["owner"] = dup_arm           # as duplicating them together remaps it
    bpy.ops.mfb.expr_game_lod_preview()
    check("a copy of the character made during the preview with a mesh it brought in: that mesh renders and selects "
          "again", not dup_mesh.hide_render and not dup_mesh.hide_select and G.PROP_SHOWN not in dup_mesh
          and not dup_arm.get(rig.PROP_LOD_PREVIEW))
    bpy.data.objects.remove(dup_mesh)
    bpy.data.objects.remove(dup_arm)
    bpy.ops.mfb.expr_game_lod_preview()
    lone = bpy.data.objects[assembled[0]]
    own_coll = next(c for c in lone.users_collection if c.name in home[lone.name])
    own_coll.objects.unlink(lone)                       # the preview's collection is now its only one
    bpy.ops.mfb.expr_game_lod_preview()
    check("a mesh taken out of its own collection during the preview stays in the scene",
          lone.name in bpy.context.scene.objects)
    for c in list(lone.users_collection):
        c.objects.unlink(lone)
    own_coll.objects.link(lone)

    # --- rig LOD 2, preview LOD 0, back: joints LOD 2 doesn't drive are at rest again
    if smile is not None and n_lods > 2:
        arm[rig.PROP_LOD] = 2
        st.game_lod = 0
        pose(arm, smile)
        hand = arm.pose.bones[gone_bones(arm, dna, 0, 2)[0]]
        hand.rotation_euler = (0.3, 0.0, 0.0)               # posed by hand: the rig at LOD 2 leaves it alone
        bpy.ops.mfb.expr_game_lod_preview()
        n_gone, worst = off_rest(arm, dna, 0, 2, skip={hand.name})
        check("previewing LOD 0 from rig LOD 2 moves joints LOD 2 doesn't drive", worst > 1e-3, f"{worst:.3f}")
        bpy.ops.mfb.expr_game_lod_preview()
        n_gone, worst = off_rest(arm, dna, 0, 2, skip={hand.name})
        check("back at rig LOD 2, those joints are at rest", worst < 1e-6,
              f"{n_gone} joints, largest offset {worst:.4f}")
        check("and the one posed by hand has its pose back", abs(hand.rotation_euler.x - 0.3) < 1e-6,
              f"{hand.rotation_euler.x:.3f}")

        # undo the preview, then redo it and stop: the hand pose stays
        arm_name, hand_name = arm.name, hand.name
        bpy.ops.ed.undo_push(message="hand pose")
        bpy.ops.mfb.expr_game_lod_preview()
        bpy.ops.ed.undo_push(message="preview")
        for _ in range(3):
            bpy.ops.ed.undo()
            if not G.previewing(bpy.data.objects[arm_name]):
                break
        arm = bpy.data.objects[arm_name]
        rig._on_update()
        x = arm.pose.bones[hand_name].rotation_euler.x
        check("undoing the preview keeps the hand pose", not G.previewing(arm) and abs(x - 0.3) < 1e-6, f"{x:.3f}")
        bpy.ops.ed.redo()
        arm = bpy.data.objects[arm_name]
        rig._on_update()
        redone = G.previewing(arm)
        G.stop(arm)
        x = arm.pose.bones[hand_name].rotation_euler.x
        check("redoing it, then stopping, keeps the hand pose", redone and abs(x - 0.3) < 1e-6, f"{x:.3f}")
        st = bpy.context.scene.mfb_expr
        hand = arm.pose.bones[hand_name]

        # a bone the body rig of a combined skeleton drives too keeps that rig's pose; held by the Pose Editor,
        # the body rig writes nothing, and the bone gets back what it had
        other_bone = arm.pose.bones[next(n for n in gone_bones(arm, dna, 0, 2) if n != hand_name)]
        with BodyRig(arm, other_bone.name, 0.2):
            bpy.ops.mfb.expr_game_lod_preview()
            bpy.ops.mfb.expr_game_lod_preview()
        check("a bone the body rig drives keeps that rig's pose when the preview stops",
              abs(other_bone.rotation_euler.x - 0.2) < 1e-6, f"{other_bone.rotation_euler.x:.3f}")
        other_bone.rotation_euler = (0.25, 0.0, 0.0)    # a body pose being edited
        with BodyRig(arm, other_bone.name, 0.2, held=True):
            bpy.ops.mfb.expr_game_lod_preview()
            bpy.ops.mfb.expr_game_lod_preview()
        check("held by the Pose Editor, it gets back the pose being edited",
              abs(other_bone.rotation_euler.x - 0.25) < 1e-6, f"{other_bone.rotation_euler.x:.3f}")
        with BodyRig(arm, other_bone.name, 0.2, held=True):
            bpy.ops.mfb.expr_game_lod_preview()
            other_bone.rotation_euler = (0.45, 0.0, 0.0)    # adjusted during the preview
            bpy.ops.mfb.expr_game_lod_preview()
        check("and keeps an adjustment made during the preview", abs(other_bone.rotation_euler.x - 0.45) < 1e-6,
              f"{other_bone.rotation_euler.x:.3f}")
        other_bone.rotation_euler = (0.0, 0.0, 0.0)

        # the head's DNA file is missing when the preview stops (a .blend opened elsewhere)
        shared = arm.pose.bones[driven_at(arm, dna, (0, 2), skip={hand_name, other_bone.name})]
        shared.rotation_euler = (0.35, 0.0, 0.0)        # by hand, on a bone both LODs drive
        y_head = XU._head_mesh(arm)
        weights = shape_values(y_head)
        root = rig._face_root(arm)
        map_attrs = [rig.map_attr_name(n) for n in dna.definition.animated_map_names]
        root_before = [root.get(a) for a in map_attrs]
        maps_before = arm[rig.PROP_MAPS].to_dict() if rig.PROP_MAPS in arm else {}
        bpy.ops.mfb.expr_game_lod_preview()
        root_during = [root.get(a) for a in map_attrs]
        dna_path = arm["mfb_head_dna"]
        arm["mfb_head_dna"] = str(out / "missing.dna")
        rig.clear_cache()
        try:
            G.stop(arm)
            error = ""
        except Exception as exc:
            error = repr(exc)
        check("with the DNA file missing, stopping still ends the preview and gives the hand pose back",
              not error and not G.previewing(arm) and abs(hand.rotation_euler.x - 0.3) < 1e-6
              and all(o.visible_get() for o in head_meshes(arm, 0)), error or f"{hand.rotation_euler.x:.3f}")
        check("and a bone both LODs drive gets back what it had", abs(shared.rotation_euler.x - 0.35) < 1e-6,
              f"{shared.name} at {shared.rotation_euler.x:.3f}")
        check("and the head has the shape weights it had", np.allclose(shape_values(y_head), weights, atol=1e-6),
              f"max {shape_values(y_head).max():.2f}, {weights.max():.2f} before")
        root_after = [root.get(a) for a in map_attrs]
        maps_after = arm[rig.PROP_MAPS].to_dict() if rig.PROP_MAPS in arm else {}
        check("and the face root and the armature have the wrinkle map values they had (what Key Face keys)",
              root_during != root_before and root_after == root_before and maps_after == maps_before,
              f"{sum(a != b for a, b in zip(root_after, root_before))} root values differ")
        arm["mfb_head_dna"] = dna_path
        rig.clear_cache()
        rig.update_rig(arm, force=True)

        # a head mesh the preview wrote, taken off the armature during it, gets its shape weights back
        weights = shape_values(y_head)
        bpy.ops.mfb.expr_game_lod_preview()
        written = shape_values(y_head).max()
        y_head.parent = None
        bpy.ops.mfb.expr_game_lod_preview()
        check("a head mesh taken off the armature during the preview gets its shape weights back",
              written > 0.5 and np.allclose(shape_values(y_head), weights, atol=1e-6),
              f"max {shape_values(y_head).max():.2f}, {weights.max():.2f} before, {written:.2f} in the preview")
        y_head.parent = arm
        rig.update_rig(arm, force=True)

        # nothing hidden, built or shown (the game LOD's meshes are on view already), the preview's collection
        # deleted: a copy of the armature still isn't previewing, and stopping it leaves the original's preview
        wanted0 = {int(m) for m in dna.definition.lod_meshes.for_lod(0)}
        off = [o for o in G._head_meshes(arm) if o.visible_get() and int(o[G.PROP_MESH_INDEX]) not in wanted0]
        for o in off:
            o.hide_set(True)
        bpy.ops.mfb.expr_game_lod_preview()
        state = arm[rig.PROP_LOD_PREVIEW]
        bare = not any(len(state.get(k) or {}) for k in ("built", "shown", "hidden"))
        dup5 = arm.copy()
        bpy.context.scene.collection.objects.link(dup5)
        bpy.data.collections.remove(next(c for c in bpy.data.collections if c.get(rig.PROP_PREVIEW_OWNER) == arm))
        check("with only meshes already on view and the preview's collection deleted, a copy isn't previewing",
              bare and not G.previewing(dup5) and G.previewing(arm))
        G.stop(dup5)
        check("and stopping the copy leaves the original's preview",
              G.previewing(arm) and "pose" in arm[rig.PROP_LOD_PREVIEW])
        dup6 = arm.copy()
        bpy.context.scene.collection.objects.link(dup6)
        kept = [o for o in arm.children if o.type == "MESH" and o.visible_get() and not o.get(G.PROP_BUILT)]
        for o in kept:
            o.parent = dup6
        check("nor one the meshes on view were moved to", kept and not G.previewing(dup6) and G.previewing(arm))
        G.stop(dup6)
        check("and stopping that one leaves the original's preview",
              G.previewing(arm) and "pose" in arm[rig.PROP_LOD_PREVIEW])
        for o in kept:
            o.parent = arm
        G.stop(arm)
        bpy.data.objects.remove(dup5)
        bpy.data.objects.remove(dup6)
        for o in off:
            o.hide_set(False)

        # undoing another edit, then the preview: the joints it doesn't drive are still put at rest
        arm[rig.PROP_LOD] = 0
        arm[G.PROP_GAME_LOD] = GAME
        pose(arm, smile)
        bpy.ops.ed.undo_push(message="expression")
        mover = bpy.data.objects.new("moved then undone", None)
        bpy.context.scene.collection.objects.link(mover)
        bpy.ops.ed.undo_push(message="add")
        mover.location.x = 1.0
        bpy.ops.ed.undo_push(message="move")
        bpy.ops.ed.undo()
        arm = bpy.data.objects[arm_name]
        st = bpy.context.scene.mfb_expr
        rig._on_update()
        bpy.ops.mfb.expr_game_lod_preview()
        n_gone, worst = off_rest(arm, dna, 0, GAME)
        check(f"after undoing another edit, the preview puts joints LOD {GAME} doesn't drive at rest", worst < 1e-6,
              f"{n_gone} joints, largest offset {worst:.4f}")
        bpy.ops.mfb.expr_game_lod_preview()

    # --- the head in the scene's own collection
    arm, st = setup("M", lods={0, GAME})
    for o in head_meshes(arm, 0):
        for c in list(o.users_collection):
            c.objects.unlink(o)
        bpy.context.scene.collection.objects.link(o)
    assembled = [o.name for o in head_meshes(arm, GAME)]
    bpy.ops.mfb.expr_game_lod_preview()
    check("head in the scene's own collection: the assembled LOD 1 meshes are shown",
          all(bpy.data.objects[n].visible_get() for n in assembled))
    bpy.ops.mfb.expr_game_lod_preview()
    check("and after the preview, back in their own collection only, hidden",
          all(len(bpy.data.objects[n].users_collection) == 1 and not bpy.data.objects[n].visible_get()
              for n in assembled))

    # --- the head shown through a second collection while its own is hidden
    arm, st = setup("V")
    lod0 = head_meshes(arm, 0)
    second = bpy.data.collections.new("V second")
    bpy.context.scene.collection.children.link(second)
    for o in lod0:
        second.objects.link(o)
    first = lod0[0].users_collection[0]                 # the one a mesh lists first, whichever it is
    layer_collection(bpy.context.view_layer.layer_collection, first.name).hide_viewport = True
    check("the head is shown through its other collection while the first it lists is hidden",
          all(o.visible_get() for o in lod0), first.name)
    bpy.ops.mfb.expr_game_lod_preview()
    built = [o for o in arm.children if o.get(G.PROP_BUILT)]
    check("its preview meshes are visible", built and all(o.visible_get() for o in built), f"{len(built)} built")
    bpy.ops.mfb.expr_game_lod_preview()

    # --- two characters, each with a sculpt
    reset_scene()
    arms = {n: assemble(AssembleOptions(head_dna=head_path, name=n, materials=False))["armatures"]["head"]
            for n in ("P", "Q")}
    st = bpy.context.scene.mfb_expr
    sculpts = {}
    for n, a in arms.items():
        st.armature = a
        bpy.ops.mfb.expr_refresh()
        st.game_lod = GAME
        st.mode = "EXPRESSION"
        before = set(bpy.context.scene.objects)
        bpy.ops.mfb.expr_sculpt()
        sculpts[n] = next(o for o in bpy.context.scene.objects if "mfb_sculpt_for" in o and o not in before)
    toggle(arms["P"], st)
    check("a preview hides its own character's sculpt only",
          not sculpts["P"].visible_get() and sculpts["Q"].visible_get())
    toggle(arms["Q"], st)
    toggle(arms["Q"], st)
    check("stopping another character's preview leaves this one's sculpt hidden",
          not sculpts["P"].visible_get() and sculpts["Q"].visible_get())
    toggle(arms["P"], st)
    check("stopping its own preview shows it again", sculpts["P"].visible_get())
    del sculpts["Q"][G.SCULPT_RIG]                      # made before sculpt meshes recorded their character
    toggle(arms["P"], st)
    check("with two heads, a sculpt that doesn't say whose it is stays visible", sculpts["Q"].visible_get())
    p_mesh = next(o for o in head_meshes(arms["P"], 0) if G.PROP_HIDDEN in o)
    first_layer = bpy.context.view_layer
    layer_copy = bpy.context.scene.view_layers.new("P copy")    # Copy Settings: its id, its hidden objects
    layer_copy[G.PROP_LAYER_ID] = first_layer[G.PROP_LAYER_ID]
    p_mesh.hide_set(True, view_layer=layer_copy)
    toggle(arms["Q"], st)                               # Q's preview gives the layer it starts in an id of its own
    toggle(arms["P"], st)
    check("a view layer copied between two previews' starts: the first gets its meshes back in both",
          p_mesh.visible_get(view_layer=first_layer) and p_mesh.visible_get(view_layer=layer_copy))
    bpy.context.scene.view_layers.remove(layer_copy)
    toggle(arms["P"], st)
    q_mesh = next(o for o in arms["Q"].children if o.get(G.PROP_BUILT))
    p_coll = next(c for c in bpy.context.scene.collection.children
                  if any(o.get(G.PROP_BUILT) and o.parent == arms["P"] for o in c.objects))
    p_coll.objects.link(q_mesh)                         # one of Q's preview meshes linked into P's collection
    q_copy = q_mesh.copy()                              # and a copy of one, kept elsewhere, not rendering
    bpy.context.scene.collection.objects.link(q_copy)
    toggle(arms["P"], st)
    check("stopping one preview leaves the other's meshes, even one linked into its collection",
          exists(q_mesh) and q_mesh.get(G.PROP_BUILT) and q_mesh.visible_get())
    check("and leaves a copy of the other's mesh as it is", q_copy.get(G.PROP_BUILT) and q_copy.hide_render)
    toggle(arms["Q"], st)
    check("stopping the other makes that copy an ordinary mesh",
          exists(q_copy) and not q_copy.get(G.PROP_BUILT) and not q_copy.hide_render)
    bpy.data.objects.remove(q_copy)

    # a head mesh moved to another character (one without a face board) during a preview: what that character's
    # face rig gives it stays
    if smile is not None:
        p = arms["P"]
        r_arm = assemble(AssembleOptions(head_dna=head_path, name="R", materials=False,
                                         face_board=False))["armatures"]["head"]
        p[G.PROP_GAME_LOD] = 0                          # P's own LOD: its head is on view, written by the preview
        p_head = XU._head_mesh(p)
        XU._set_raw(p, {})
        neutral = shape_values(p_head)
        toggle(p, st)
        pose(p, smile)
        smiled = shape_values(p_head)
        p_head.parent = r_arm                           # R hasn't run: no face board, Face Board mode
        toggle(p, st)
        check("a head mesh moved during a preview to a head whose face rig hasn't run gets its weights back",
              smiled.max() > 0.5 and np.allclose(shape_values(p_head), neutral, atol=1e-6),
              f"max {shape_values(p_head).max():.2f}, {smiled.max():.2f} in the preview")
        p_head.parent = p
        XU._set_raw(p, {})
        toggle(p, st)
        p_head.parent = r_arm
        pose(r_arm, smile)                              # R's face rig gives its head meshes an expression
        given = shape_values(p_head)
        r_bone = r_arm.pose.bones[driven_at(r_arm, dna, (0,))]
        r_bone.rotation_euler = (0.45, 0.0, 0.0)        # and R has a bone its face rig drives posed by hand
        toggle(p, st)
        check("stopping a preview leaves the bones of the head its head mesh was moved to as they are",
              abs(r_bone.rotation_euler.x - 0.45) < 1e-6, f"{r_bone.name} at {r_bone.rotation_euler.x:.3f}")
        r_bone.rotation_euler = (0.0, 0.0, 0.0)
        check("a head mesh moved to another character during a preview keeps what that character's face rig gave it",
              given.max() > 0.5 and np.allclose(shape_values(p_head), given, atol=1e-6),
              f"max {shape_values(p_head).max():.2f}, {given.max():.2f} given")
        p_head.parent = p
        p[G.PROP_GAME_LOD] = GAME

    # --- a head assembled in centimetres
    arm, st = setup("C", metres=False)
    bpy.ops.mfb.expr_game_lod_preview()
    head1 = next((o for o in arm.children if o.get(G.PROP_BUILT) and o.data.name.startswith(f"head_lod{GAME}")), None)
    ratio = size(head1) / size(XU._head_mesh(arm)) if head1 else 0.0
    check("centimetres: the preview meshes are built at the head's scale", 0.8 < ratio < 1.25,
          f"size ratio {ratio:.3f}")
    bpy.ops.mfb.expr_game_lod_preview()

    # --- nothing left to say which armature previews (the scene it started in and the preview's collection deleted,
    # no mesh hidden): stopping a copy the meshes on view were moved to leaves the original its preview
    arm, st = setup("K", face_board=False)
    k_head = XU._head_mesh(arm)
    first = bpy.context.scene
    bpy.ops.scene.new(type="EMPTY")                     # the scene the preview starts in
    there = bpy.context.scene
    for o in [arm, *arm.children]:
        there.collection.objects.link(o)
    XU._set_raw(arm, {})
    neutral = shape_values(k_head)
    G.start(arm, pose_ui.working_dna(arm, "head"), 0)   # its own LOD: nothing hidden or built
    if smile is not None:
        pose(arm, smile)                                # an expression during the preview
    smiled = shape_values(k_head)
    arm[rig.PROP_DRIVE] = "BOARD"                       # then the face rig no longer runs (no face board)
    on_view = [o for o in arm.children if o.type == "MESH" and o != k_head]    # the head stays with the original
    dup7 = arm.copy()
    first.collection.objects.link(dup7)
    for o in on_view:
        o.parent = dup7
    bpy.data.collections.remove(next(c for c in bpy.data.collections if c.get(rig.PROP_PREVIEW_OWNER) == arm))
    bpy.data.scenes.remove(there)
    G.stop(dup7)
    check("with nothing left to say which armature previews, stopping a copy the meshes on view were moved to leaves "
          "the original its preview", bpy.context.scene == first and not G.previewing(dup7) and G.previewing(arm)
          and "pose" in arm[rig.PROP_LOD_PREVIEW])
    for o in on_view:
        o.parent = arm
    G.stop(arm)
    check("and stopping the original ends it, its head back to the weights it had",
          not G.previewing(arm) and rig.rig_lod(arm, "head") == 0
          and (smile is None or smiled.max() > 0.5 and np.allclose(shape_values(k_head), neutral, atol=1e-6)),
          f"max {shape_values(k_head).max():.2f}, {smiled.max():.2f} in the preview")
    bpy.data.objects.remove(dup7)

    # --- two heads without a face board: a head mesh one previews, moved to the other, which records it too as its
    # preview starts, then back: it gets the first one's weights back as both end with no face rig running
    if smile is not None:
        reset_scene()
        u, v = (assemble(AssembleOptions(head_dna=head_path, name=n, materials=False, face_board=False))
                ["armatures"]["head"] for n in ("U", "V"))
        u_head = XU._head_mesh(u)
        XU._set_raw(u, {})
        XU._set_raw(v, {})
        neutral = shape_values(u_head)
        G.start(u, pose_ui.working_dna(u, "head"), 0)
        pose(u, smile)
        smiled = shape_values(u_head)
        u[rig.PROP_DRIVE] = "BOARD"
        u_head.parent = v
        G.start(v, pose_ui.working_dna(v, "head"), 0)   # V's face rig writes the head as its preview starts
        v[rig.PROP_DRIVE] = "BOARD"
        G.stop(v)
        u_head.parent = u
        G.stop(u)
        check("a head mesh two previews recorded in turn gets the first one's weights back as both end",
              smiled.max() > 0.5 and np.allclose(shape_values(u_head), neutral, atol=1e-6),
              f"max {shape_values(u_head).max():.2f}, {smiled.max():.2f} in the first preview")

    # --- a head without a face board, left in Face Board mode
    arm, st = setup("B", face_board=False)
    hand = arm.pose.bones[gone_bones(arm, pose_ui.working_dna(arm, "head"), 0, GAME)[0]]
    hand.rotation_euler = (0.3, 0.0, 0.0)
    bpy.ops.mfb.expr_game_lod_preview()
    check("without a face board, the status says the face rig isn't running", "isn't running" in st.status, st.status)
    b_dna = pose_ui.working_dna(arm, "head")
    quat = {j for j, _ in RigLogic(b_dna, GAME).quat_inputs}
    edit = arm.pose.bones[next(b_dna.definition.joint_names[j] for j in np.nonzero(RigLogic(b_dna, GAME)
                                                                                    .driven_joints())[0]
                               if b_dna.definition.joint_names[j] in arm.pose.bones
                               and b_dna.definition.joint_names[j] not in quat | {hand.name})]
    edit.rotation_euler = (0.4, 0.0, 0.0)               # posed during the preview, which doesn't run the rig
    bpy.ops.mfb.expr_game_lod_preview()
    check("a bone posed during a preview that doesn't run the face rig keeps that pose",
          abs(edit.rotation_euler.x - 0.4) < 1e-6, f"{edit.name} at {edit.rotation_euler.x:.3f}")
    bpy.ops.mfb.expr_game_lod_preview()
    bpy.ops.mfb.expr_game_lod_preview()
    check("a hand pose on a bone LOD 1 doesn't drive survives two previews", abs(hand.rotation_euler.x - 0.3) < 1e-6,
          f"{hand.name} at {hand.rotation_euler.x:.3f}")
    st.expr_index = [e.name for e in st.expressions].index("jawOpen")
    bpy.ops.mfb.expr_game_lod_preview()
    bpy.ops.mfb.expr_preview()
    check("Preview Selected during the preview runs the face rig, and the preview stays on",
          G.previewing(arm) and "isn't running" not in st.status, st.status)
    bpy.ops.mfb.expr_game_lod_preview()
    arm[rig.PROP_DRIVE] = "BOARD"                       # back to Face Board mode: the face rig ran once, no more
    hand.rotation_euler = (0.3, 0.0, 0.0)
    bpy.ops.mfb.expr_game_lod_preview()
    bpy.ops.mfb.expr_game_lod_preview()
    check("after the face rig ran once in Raw mode, a hand pose on a bone LOD 1 doesn't drive survives a preview",
          abs(hand.rotation_euler.x - 0.3) < 1e-6, f"{hand.name} at {hand.rotation_euler.x:.3f}")
    bpy.ops.mfb.expr_preview()                          # the rig runs (Raw mode) at LOD 0, then no more
    arm[rig.PROP_DRIVE] = "BOARD"
    hand.rotation_euler = (0.3, 0.0, 0.0)
    arm[rig.PROP_LOD] = GAME                            # the Face Rig LOD, changed while the rig doesn't run
    rig.update_rig(arm, force=True)
    check("and a Face Rig LOD change", abs(hand.rotation_euler.x - 0.3) < 1e-6,
          f"{hand.name} at {hand.rotation_euler.x:.3f}")
    arm[rig.PROP_LOD] = 0
    rig.update_rig(arm, force=True)

    # a bone both LODs drive, posed by hand while the rig doesn't run; the preview runs it for a while
    shared = arm.pose.bones[driven_at(arm, b_dna, (0, GAME), skip={hand.name, edit.name})]
    bpy.ops.mfb.expr_preview()
    arm[rig.PROP_DRIVE] = "BOARD"
    shared.rotation_euler = (0.35, 0.0, 0.0)
    bpy.ops.mfb.expr_game_lod_preview()
    bpy.ops.mfb.expr_preview()
    arm[rig.PROP_DRIVE] = "BOARD"
    bpy.ops.mfb.expr_game_lod_preview()
    check("a hand pose on a bone both LODs drive comes back after a preview that ran the rig for a while",
          abs(shared.rotation_euler.x - 0.35) < 1e-6, f"{shared.name} at {shared.rotation_euler.x:.3f}")

    # a bone the preview puts at rest, then turned by hand in quaternion mode during it
    bpy.ops.mfb.expr_preview()                          # the rig runs (Raw mode) at LOD 0
    bpy.ops.mfb.expr_game_lod_preview()
    turned = arm.pose.bones[next(n for n in gone_bones(arm, b_dna, 0, GAME) if n != hand.name)]
    turned.rotation_mode = "QUATERNION"
    turned.rotation_quaternion = (0.7071068, 0.7071068, 0.0, 0.0)
    arm[rig.PROP_DRIVE] = "BOARD"
    bpy.ops.mfb.expr_game_lod_preview()
    check("a bone the preview put at rest and that was then turned in quaternion mode keeps that rotation",
          abs(turned.rotation_quaternion.x - 0.7071068) < 1e-6, f"{turned.name} {tuple(turned.rotation_quaternion)}")
    turned.rotation_mode = "XYZ"

    # a bone the head and a held body rig both drive, adjusted during a preview at whose end neither rig runs
    shared_b = arm.pose.bones[driven_at(arm, b_dna, (0, GAME), skip={hand.name, turned.name})]
    with BodyRig(arm, shared_b.name, 0.2, held=True):
        bpy.ops.mfb.expr_preview()
        bpy.ops.mfb.expr_game_lod_preview()
        arm[rig.PROP_DRIVE] = "BOARD"
        shared_b.rotation_euler = (0.45, 0.0, 0.0)
        bpy.ops.mfb.expr_game_lod_preview()
    check("a bone both rigs drive, adjusted during the preview, keeps that when neither rig runs as it ends",
          abs(shared_b.rotation_euler.x - 0.45) < 1e-6, f"{shared_b.name} at {shared_b.rotation_euler.x:.3f}")
    shared_b.rotation_mode = "QUATERNION"
    with BodyRig(arm, shared_b.name, 0.2, held=True):
        bpy.ops.mfb.expr_preview()
        bpy.ops.mfb.expr_game_lod_preview()
        arm[rig.PROP_DRIVE] = "BOARD"
        shared_b.rotation_quaternion = (0.7071068, 0.7071068, 0.0, 0.0)
        bpy.ops.mfb.expr_preview()                      # the face rig runs again: it writes Euler rotations only
        arm[rig.PROP_DRIVE] = "BOARD"
        bpy.ops.mfb.expr_game_lod_preview()
    check("and so does one turned in quaternion mode, also after the face rig ran again",
          abs(shared_b.rotation_quaternion.x - 0.7071068) < 1e-6, f"{tuple(shared_b.rotation_quaternion)}")
    shared_b.rotation_mode = "XYZ"
    shared_b.rotation_euler = (0.0, 0.0, 0.0)

    # previewing the character's own LOD: a linked copy of the head (same shape keys) taken off the armature during
    # the preview leaves the head the weights the face rig gives it as the preview ends
    b_head = XU._head_mesh(arm)
    arm[G.PROP_GAME_LOD] = 0
    XU._set_raw(arm, {})
    linked = b_head.copy()
    bpy.context.scene.collection.objects.link(linked)
    bpy.ops.mfb.expr_game_lod_preview()
    bpy.ops.mfb.expr_preview()
    shown_now = shape_values(b_head)
    linked.parent = None
    bpy.ops.mfb.expr_game_lod_preview()
    check("a linked copy of the head taken off the armature during the preview leaves the head's weights",
          shown_now.max() > 0.5 and np.allclose(shape_values(b_head), shown_now, atol=1e-6),
          f"max {shape_values(b_head).max():.2f}, {shown_now.max():.2f} in the preview")
    bpy.data.objects.remove(linked)

    # the head taken off the armature during the preview, a key added and one moved: each key gets its weight back
    bpy.ops.mfb.expr_preview()
    keys = b_head.data.shape_keys.key_blocks
    before = {k.name: k.value for k in keys}
    hot = max(before, key=before.get)
    bpy.ops.mfb.expr_game_lod_preview()
    XU._set_raw(arm, {})
    b_head.parent = None
    b_head.shape_key_add(name="added during the preview")
    b_head.active_shape_key_index = keys.find(hot)
    with bpy.context.temp_override(object=b_head, active_object=b_head):
        bpy.ops.object.shape_key_move(type="TOP")
    bpy.ops.mfb.expr_game_lod_preview()
    after = {k.name: k.value for k in keys}
    check("a head taken off the armature, a shape key added and one moved, gets each key's weight back",
          before[hot] > 0.5 and keys.find(hot) == 1 and all(abs(after[n] - v) < 1e-6 for n, v in before.items()),
          f"{hot}: {after[hot]:.2f}, {before[hot]:.2f} before, now key {keys.find(hot)}")
    b_head.shape_key_remove(keys["added during the preview"])
    b_head.parent = arm
    rig.clear_cache()
    arm[G.PROP_GAME_LOD] = GAME

    # a copy of the head the preview hid, made during it (Shift+D in a view layer that shows it), follows the face
    bpy.ops.mfb.expr_preview()
    bpy.ops.mfb.expr_game_lod_preview()
    copy = b_head.copy()
    copy.data = b_head.data.copy()
    bpy.context.scene.collection.objects.link(copy)
    bpy.ops.mfb.expr_preview()
    during = shape_values(copy)
    bpy.ops.mfb.expr_game_lod_preview()
    XU._set_raw(arm, {})
    check("a copy of the head the preview hid, made during it, follows the face rig during it and after",
          during.max() < 1e-6 and np.allclose(shape_values(copy), shape_values(b_head), atol=1e-6)
          and G.PROP_HIDDEN not in copy, f"max {during.max():.2f} in the preview")
    me = copy.data
    bpy.data.objects.remove(copy)
    bpy.data.meshes.remove(me)

    # a Face Rig LOD change after the rig wrote, then a hand pose: the rig running at the new LOD leaves it
    bpy.ops.mfb.expr_preview()
    arm[rig.PROP_DRIVE] = "BOARD"
    arm[rig.PROP_LOD] = GAME
    rig._on_update()
    hand3 = arm.pose.bones[next(n for n in gone_bones(arm, b_dna, 0, GAME) if n not in (hand.name, turned.name))]
    hand3.rotation_euler = (0.33, 0.0, 0.0)
    bpy.ops.mfb.expr_preview()
    check("a hand pose made after a Face Rig LOD change survives the rig running at the new LOD",
          abs(hand3.rotation_euler.x - 0.33) < 1e-6, f"{hand3.name} at {hand3.rotation_euler.x:.3f}")
    hand3.rotation_euler = (0.0, 0.0, 0.0)

    # stale values the rig left at LOD 0: previewing the game LOD from Face Rig LOD 1 puts them at rest too
    arm[rig.PROP_LOD] = 0
    bpy.ops.mfb.expr_preview()
    arm[rig.PROP_LOD] = GAME
    bpy.ops.mfb.expr_preview()
    arm[G.PROP_GAME_LOD] = GAME
    bpy.ops.mfb.expr_game_lod_preview()
    n_gone, worst = off_rest(arm, b_dna, 0, GAME)
    check(f"previewing LOD {GAME} from Face Rig LOD {GAME} puts at rest the joints LOD 0 left",
          G.previewing(arm) and worst < 1e-6, f"{n_gone} joints, largest offset {worst:.4f}")
    bpy.ops.mfb.expr_game_lod_preview()
    arm[rig.PROP_LOD] = 0
    bpy.ops.mfb.expr_preview()

    # previewing LOD 0 from Face Rig LOD 1, stopped while the rig doesn't run, then the rig runs again at LOD 1
    arm[rig.PROP_LOD] = GAME
    arm[G.PROP_GAME_LOD] = 0
    hand2 = arm.pose.bones[next(n for n in gone_bones(arm, b_dna, 0, GAME) if n not in (hand.name, turned.name))]
    bpy.ops.mfb.expr_preview()
    hand2.rotation_euler = (0.37, 0.0, 0.0)
    bpy.ops.mfb.expr_game_lod_preview()
    arm[rig.PROP_DRIVE] = "BOARD"
    bpy.ops.mfb.expr_game_lod_preview()
    bpy.ops.mfb.expr_preview()                          # the rig runs again, at LOD 1
    check("a hand pose the preview gave back survives the rig running again at its own LOD",
          abs(hand2.rotation_euler.x - 0.37) < 1e-6, f"{hand2.name} at {hand2.rotation_euler.x:.3f}")
    arm[rig.PROP_LOD] = 0
    arm[G.PROP_GAME_LOD] = GAME
    hand2.rotation_euler = (0.0, 0.0, 0.0)

    # an expression at LOD 0, another edit undone, then the preview: the joints it doesn't drive are at rest
    b_name = arm.name
    bpy.ops.mfb.expr_preview()
    bpy.ops.ed.undo_push(message="expression")
    mover = bpy.data.objects.new("moved then undone", None)
    bpy.context.scene.collection.objects.link(mover)
    bpy.ops.ed.undo_push(message="add")
    mover.location.x = 1.0
    bpy.ops.ed.undo_push(message="move")
    bpy.ops.ed.undo()
    arm = bpy.data.objects[b_name]
    st = bpy.context.scene.mfb_expr
    rig._on_update()
    bpy.ops.mfb.expr_game_lod_preview()
    n_gone, worst = off_rest(arm, b_dna, 0, GAME)
    check(f"without a face board, after undoing another edit, the preview puts joints LOD {GAME} doesn't drive at "
          f"rest", worst < 1e-6, f"{n_gone} joints, largest offset {worst:.4f}")
    bpy.ops.mfb.expr_game_lod_preview()

    # a custom property of the user's named like a wrinkle value, on a head the preview writes (its own LOD): the
    # preview starts, and leaves one changed on the head taken off the armature during it
    b_head = XU._head_mesh(arm)
    arm[G.PROP_GAME_LOD] = 0
    XU._set_raw(arm, {})
    b_head["wm_notes"] = "the user's"
    try:
        bpy.ops.mfb.expr_game_lod_preview()
        error = ""
    except Exception as exc:
        error = repr(exc)
    ran = G.previewing(arm) and "isn't running" not in st.status      # the face rig ran as the preview started
    G.stop(arm)
    check("a custom property of the user's named like a wrinkle value doesn't keep the preview from starting",
          not error and ran and b_head.get("wm_notes") == "the user's", error or st.status)
    del b_head["wm_notes"]
    b_head["wm_user"] = 1.0
    bpy.ops.mfb.expr_game_lod_preview()
    b_head.parent = None
    b_head["wm_user"] = 2.0
    bpy.ops.mfb.expr_game_lod_preview()
    check("nor does the preview change one", b_head.get("wm_user") == 2.0, str(b_head.get("wm_user")))
    del b_head["wm_user"]
    b_head.parent = arm

    # the head taken off the armature during the preview and given another mesh (another character's head): its
    # own mesh gets its weights back, the other keeps its own
    own_me = b_head.data
    other_me = own_me.copy()
    for k in other_me.shape_keys.key_blocks:
        k.value = 0.9
    neutral = shape_values(b_head)
    bpy.ops.mfb.expr_game_lod_preview()
    bpy.ops.mfb.expr_preview()
    smiled = shape_values(b_head)
    b_head.parent = None
    b_head.data = other_me
    bpy.ops.mfb.expr_game_lod_preview()
    own_now = np.array([k.value for k in own_me.shape_keys.key_blocks], np.float32)
    other_now = np.array([k.value for k in other_me.shape_keys.key_blocks], np.float32)
    check("a head taken off the armature and given another mesh: its own mesh gets its weights back, the other keeps "
          "its own", smiled.max() > 0.5 and np.allclose(own_now, neutral, atol=1e-6) and np.allclose(other_now, 0.9),
          f"own max {own_now.max():.2f} ({smiled.max():.2f} in the preview), other {other_now.min():.2f}")
    b_head.data = own_me
    bpy.data.meshes.remove(other_me)
    b_head.parent = arm

    # a second head on the armature, taken off it during the preview and given a new set of shape keys: they keep the
    # weights given them
    twin = b_head.copy()
    twin.data = b_head.data.copy()
    bpy.context.scene.collection.objects.link(twin)
    XU._set_raw(arm, {})
    bpy.ops.mfb.expr_game_lod_preview()
    bpy.ops.mfb.expr_preview()
    name = twin.data.shape_keys.key_blocks[1].name
    twin.parent = None
    twin.shape_key_clear()
    twin.shape_key_add(name="Basis")
    twin.shape_key_add(name=name).value = 0.9
    bpy.ops.mfb.expr_game_lod_preview()
    value = twin.data.shape_keys.key_blocks[name].value
    check("a head taken off the armature during the preview and given a new set of shape keys keeps their weights",
          abs(value - 0.9) < 1e-6, f"{name} at {value:.2f}")
    me = twin.data
    bpy.data.objects.remove(twin)
    bpy.data.meshes.remove(me)

    # a head whose wrinkle values the face rig stops writing during the preview (wrinkles turned off): they come back
    wrinkler = max((c for c, e in graph.items() if not e.is_psd and top.maps[c]), key=lambda c: top.maps[c],
                   default=None)
    if wrinkler is not None:
        b_head["mfb_wrinkles"] = True
        XU._set_raw(arm, {})
        wm = {k: float(b_head[k]) for k in b_head.keys() if k.startswith("wm_")}
        bpy.ops.mfb.expr_game_lod_preview()
        pose(arm, wrinkler)
        changed = [k for k, v in wm.items() if abs(float(b_head[k]) - v) > 1e-6]
        b_head["mfb_wrinkles"] = False
        bpy.ops.mfb.expr_game_lod_preview()
        check("a head whose wrinkle values the face rig stops writing during the preview gets them back",
              wm and changed and all(abs(float(b_head[k]) - v) < 1e-6 for k, v in wm.items()),
              f"{len(changed)} changed in the preview, {sum(abs(float(b_head[k]) - v) > 1e-6 for k, v in wm.items())} "
              f"still changed")
        for k in ["mfb_wrinkles", *wm]:
            del b_head[k]
    arm[G.PROP_GAME_LOD] = GAME

    # a mesh built for the preview, given (by the user) the mesh of a standalone head: that head gets its weights
    stand = b_head.copy()
    stand.data = b_head.data.copy()
    stand.parent = None
    bpy.context.scene.collection.objects.link(stand)
    for k in stand.data.shape_keys.key_blocks:
        k.value = 0.2
    XU._set_raw(arm, {})
    bpy.ops.mfb.expr_game_lod_preview()
    built_head = next(o for o in arm.children if o.get(G.PROP_BUILT) and o.data.name.startswith(f"head_lod{GAME}"))
    built_me = built_head.data
    built_head.data = stand.data
    bpy.ops.mfb.expr_preview()
    during = shape_values(stand)
    bpy.ops.mfb.expr_game_lod_preview()
    try:
        built_gone = built_me.name not in bpy.data.meshes
    except ReferenceError:
        built_gone = True
    check("a mesh built for the preview and given a standalone head's mesh: that head gets its weights back, the mesh "
          "built removed", not np.allclose(during, 0.2) and np.allclose(shape_values(stand), 0.2, atol=1e-6)
          and built_gone, f"{shape_values(stand).min():.2f} to {shape_values(stand).max():.2f}, "
                          f"{during.max():.2f} in the preview")
    me = stand.data
    bpy.data.objects.remove(stand)
    bpy.data.meshes.remove(me)

    # a mesh of the user's given to a mesh built for the preview, as its only user, stays when the preview ends; a
    # preview mesh's own mesh, kept by an ordinary object, becomes the user's
    variant = bpy.data.meshes.new("a variant of the user's")
    bpy.ops.mfb.expr_game_lod_preview()
    built = [o for o in arm.children if o.get(G.PROP_BUILT)]
    built[0].data = variant
    keeper = bpy.data.objects.new("keeps a preview mesh", built[1].data)
    bpy.context.scene.collection.objects.link(keeper)
    bpy.ops.mfb.expr_game_lod_preview()
    try:
        variant_kept = variant.name in bpy.data.meshes
    except ReferenceError:
        variant_kept = False
    check("a mesh of the user's given to a mesh built for the preview, as its only user, stays", variant_kept)
    check("and a preview mesh's own mesh kept by an ordinary object becomes the user's",
          G.PROP_BUILT not in keeper.data)
    me = keeper.data
    bpy.data.objects.remove(keeper)
    bpy.data.meshes.remove(me)
    if variant_kept:
        bpy.data.meshes.remove(variant)

    # a second head whose set of shape keys is made anew during the preview and written then, taken off the armature
    # afterwards: the new set gets back the weights it had
    arm[G.PROP_GAME_LOD] = 0
    twin = b_head.copy()
    twin.data = b_head.data.copy()
    bpy.context.scene.collection.objects.link(twin)
    XU._set_raw(arm, {})
    bpy.ops.mfb.expr_game_lod_preview()
    name = twin.data.shape_keys.key_blocks[1].name
    twin.shape_key_clear()
    twin.shape_key_add(name="Basis")
    twin.shape_key_add(name=name).value = 0.9
    bpy.ops.mfb.expr_preview()
    during = twin.data.shape_keys.key_blocks[name].value
    twin.parent = None
    bpy.ops.mfb.expr_game_lod_preview()
    value = twin.data.shape_keys.key_blocks[name].value
    check("a set of shape keys made anew during the preview on an attached head, and written then, gets back the "
          "weights it had", abs(during - 0.9) > 1e-3 and abs(value - 0.9) < 1e-6,
          f"{name} at {value:.2f}, {during:.2f} in the preview")
    me = twin.data
    bpy.data.objects.remove(twin)
    bpy.data.meshes.remove(me)
    arm[G.PROP_GAME_LOD] = GAME

    # a linked copy of the head the preview hid, made during it (Alt+D in a view layer that shows the head) and
    # written by the face rig, deleted before the preview ends while the rig doesn't run: the head gets its weights
    if smile is not None:
        pose(arm, smile)                                # shapes at LOD 0, in Raw mode
        before = shape_values(b_head)
        bpy.ops.mfb.expr_game_lod_preview()             # hides the head
        alt_d = b_head.copy()
        bpy.context.scene.collection.objects.link(alt_d)
        bpy.ops.mfb.expr_preview()                      # the face rig writes the copy, at the game LOD
        during = shape_values(b_head)
        bpy.data.objects.remove(alt_d)
        arm[rig.PROP_DRIVE] = "BOARD"
        bpy.ops.mfb.expr_game_lod_preview()
        check("a linked copy of the head the preview hid, made and deleted during it, leaves the head its weights",
              not np.allclose(during, before, atol=1e-6) and np.allclose(shape_values(b_head), before, atol=1e-6),
              f"max {shape_values(b_head).max():.2f}, {before.max():.2f} before, {during.max():.2f} in the preview")

    # a head mesh copied (Shift+D) during the preview and written then: the copy gets the weights the head had too
    if smile is not None:
        XU._set_raw(arm, {})
        before = shape_values(b_head)
        arm[G.PROP_GAME_LOD] = 0                        # its own LOD: the head is on view, written by the preview
        bpy.ops.mfb.expr_game_lod_preview()
        pose(arm, smile)
        shift_d = b_head.copy()
        shift_d.data = b_head.data.copy()
        bpy.context.scene.collection.objects.link(shift_d)
        bpy.ops.mfb.expr_preview()                      # the face rig writes the copy
        during = shape_values(shift_d)
        arm[rig.PROP_DRIVE] = "BOARD"
        bpy.ops.mfb.expr_game_lod_preview()
        check("a head mesh copied during the preview and written then gets the weights the head had",
              not np.allclose(during, before, atol=1e-6) and np.allclose(shape_values(shift_d), before, atol=1e-6)
              and np.allclose(shape_values(b_head), before, atol=1e-6),
              f"max {shape_values(shift_d).max():.2f}, {before.max():.2f} before, {during.max():.2f} in the preview")
        me = shift_d.data
        bpy.data.objects.remove(shift_d)
        bpy.data.meshes.remove(me)
        arm[G.PROP_GAME_LOD] = GAME

    # a face rig that never wrote wrinkle values: a preview that gives the face root its first ones, ended while
    # the rig doesn't run, takes them away again
    root = rig._face_root(arm)
    attrs = [rig.map_attr_name(n) for n in b_dna.definition.animated_map_names]
    for a in attrs:
        if a in root:
            del root[a]
    if rig.PROP_MAPS in arm:
        del arm[rig.PROP_MAPS]
    arm[rig.PROP_DRIVE] = "BOARD"
    bpy.ops.mfb.expr_game_lod_preview()
    bpy.ops.mfb.expr_preview()
    during = [a for a in attrs if a in root]
    arm[rig.PROP_DRIVE] = "BOARD"
    bpy.ops.mfb.expr_game_lod_preview()
    check("wrinkle values a preview gave the face root first are taken away again when the face rig doesn't run",
          attrs and len(during) == len(attrs) and not any(a in root for a in attrs) and rig.PROP_MAPS not in arm,
          f"{sum(a in root for a in attrs)} of {len(attrs)} left")

    # a combined character whose body DNA is missing as the preview ends: the face rig still runs at its own LOD
    XU._set_raw(arm, {})
    bpy.ops.mfb.expr_game_lod_preview()
    bpy.ops.mfb.expr_preview()
    arm[rig.PROP_BODY_DNA] = str(out / "missing_body.dna")
    arm[rig.PROP_BODY_RIG] = True
    bpy.ops.mfb.expr_game_lod_preview()
    left_w, left_p = shape_values(b_head), np.float32([rig.pose_transforms(pb) for pb in arm.pose.bones])
    del arm[rig.PROP_BODY_DNA], arm[rig.PROP_BODY_RIG]
    rig.update_face(arm, force=True)
    ref_w, ref_p = shape_values(b_head), np.float32([rig.pose_transforms(pb) for pb in arm.pose.bones])
    check("with the body DNA missing as the preview ends, the face rig still runs at the character's own LOD",
          not G.previewing(arm) and ref_w.max() > 0.5 and np.allclose(left_w, ref_w, atol=1e-6)
          and np.allclose(left_p, ref_p, atol=1e-5), f"max {left_w.max():.2f}, {ref_w.max():.2f} at its own LOD")

    # an adjustment made during the preview survives saving and reopening before the preview ends
    if bpy.app.background:
        shared_name = driven_at(arm, b_dna, (0, GAME))
        bpy.ops.mfb.expr_preview()
        bpy.ops.mfb.expr_game_lod_preview()
        arm[rig.PROP_DRIVE] = "BOARD"
        arm.pose.bones[shared_name].rotation_euler = (0.45, 0.0, 0.0)
        bpy.ops.wm.save_as_mainfile(filepath=str(out / "game_lod_board.blend"))
        bpy.ops.wm.open_mainfile(filepath=str(out / "game_lod_board.blend"))
        arm = bpy.data.objects[b_name]
        G.stop(arm)
        x = arm.pose.bones[shared_name].rotation_euler.x
        check("an adjustment made during the preview survives saving and reopening before it ends",
              not G.previewing(arm) and abs(x - 0.45) < 1e-6, f"{shared_name} at {x:.3f}")
        arm.pose.bones[shared_name].rotation_euler = (0.0, 0.0, 0.0)

    # face bones deleted after the rig ran: the preview starts and stops
    last = sorted(rig.driven_bones(rig.cached_runtime(arm, "head")))[-5:]
    names = [arm.pose.bones[i].name for i in last]
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    for n in names:
        arm.data.edit_bones.remove(arm.data.edit_bones[n])
    bpy.ops.object.mode_set(mode="OBJECT")
    try:
        bpy.ops.mfb.expr_game_lod_preview()
        bpy.ops.mfb.expr_game_lod_preview()
        error = ""
    except Exception as exc:
        error = repr(exc)
    check("after face bones are deleted, the preview starts and stops", not error and not G.previewing(arm), error)

    # Key Face in Raw mode during the preview ends it, and keys the wrinkle values of the character's own LOD
    arm, st = setup("F")
    f_dna = pose_ui.working_dna(arm, "head")
    far = min(n_lods - 1, GAME + 1)                     # a MetaHuman head's LODs 0 and 1 share their wrinkle maps
    near, fewer = X.lod_reach(f_dna, 0).maps, X.lod_reach(f_dna, far).maps
    wr = max(range(len(f_dna.definition.raw_control_names)), key=lambda c: int(near[c]) - int(fewer[c]))
    if near[wr] > fewer[wr]:
        pose(arm, wr)                                   # Raw mode, at LOD 0
        arm[G.PROP_GAME_LOD] = far
        bpy.ops.mfb.expr_game_lod_preview()
        pose(arm, wr)                                   # the face root has the game LOD's wrinkle values meanwhile
        bpy.ops.mfb.key_face()
        ended = not G.previewing(arm)
        if not ended:
            G.stop(arm)
        rig.update_face(arm, force=True)
        root = rig._face_root(arm)
        frame = bpy.context.scene.frame_current
        keyed = {fc.data_path: fc.evaluate(frame) for fc in fcurves(arm)}
        paths = {a: f'pose.bones["{rig.FACE_ROOT}"]["{a}"]' for a in
                 (rig.map_attr_name(n) for n in f_dna.definition.animated_map_names)}
        wrong = [a for a, p in paths.items() if p in keyed and abs(keyed[p] - float(root[a])) > 1e-5]
        check("Key Face in Raw mode during the preview ends it and keys the wrinkle values of the character's own LOD",
              ended and any(p in keyed for p in paths.values()) and not wrong, f"{len(wrong)} keyed otherwise")

    # a live face rig at LOD 2, its preview at LOD 0: a bone posed by hand during the preview on a joint only LOD 0
    # drives keeps that pose when the preview ends after saving and reopening (the rig runs as the file opens)
    if bpy.app.background:
        arm, st = setup("L")
        arm[rig.PROP_LOD] = min(n_lods - 1, 2)
        rig.update_rig(arm, force=True)
        G.start(arm, pose_ui.working_dna(arm, "head"), 0)
        only_name = gone_bones(arm, pose_ui.working_dna(arm, "head"), 0, arm[rig.PROP_LOD])[-1]
        arm.pose.bones[only_name].rotation_euler = (0.45, 0.0, 0.0)
        l_name = arm.name
        bpy.ops.wm.save_as_mainfile(filepath=str(out / "game_lod_live.blend"))
        bpy.ops.wm.open_mainfile(filepath=str(out / "game_lod_live.blend"))
        arm = bpy.data.objects[l_name]
        G.stop(arm)
        x = arm.pose.bones[only_name].rotation_euler.x
        check("a bone posed during the preview on a joint only its LOD drives, the face rig running, keeps that pose "
              "when the preview ends after saving and reopening", not G.previewing(arm) and abs(x - 0.45) < 1e-6,
              f"{only_name} at {x:.3f}")

    # --- baked characters (bake.py: a baked one plays its bake, its rigs held)
    if smile is not None:
        def two(names):
            reset_scene()
            sc = bpy.context.scene
            sc.frame_start = sc.frame_end = sc.frame_current = 1
            return [assemble(AssembleOptions(head_dna=head_path, name=n, materials=False))["armatures"]["head"]
                    for n in names]                     # with a face board: a rig the bake takes (Raw mode here)

        def pose_keyed(a, control):
            """pose(), keyed: assembly keys the raw attributes, so an unkeyed value wouldn't last a frame change."""
            pose(a, control)
            a.pose.bones[rig.FACE_ROOT].keyframe_insert(
                f'["{rig.raw_attr_name(dna.definition.raw_control_names[control])}"]', frame=1, group=rig.FACE_ROOT)

        u, v = two(("U2", "V2"))                        # U's head mesh moved to V, then V baked: V's bake has it
        u_head = XU._head_mesh(u)
        XU._set_raw(u, {})
        neutral = shape_values(u_head)
        pose_keyed(v, smile)
        G.start(u, pose_ui.working_dna(u, "head"), 0)
        u_head.parent = v
        r = bpy.ops.mfb.bake_rig(armature=v.name)
        shown = shape_values(u_head)
        vb = v.pose.bones[min(rig.driven_bones(rig.cached_runtime(v, "head")))]
        with rig.handlers_paused():
            vb.location.x += 0.01                       # V's own bone, edited by hand: the preview never had it
        edited = tuple(vb.location)
        XU._set_raw(u, {})
        G.stop(u)
        check("a head mesh moved to another head, baked since, keeps that bake when the preview ends",
              r == {"FINISHED"} and shown.max() > 0.5 and np.allclose(shape_values(u_head), shown, atol=1e-6),
              f"max {shape_values(u_head).max():.2f}, {shown.max():.2f} in the bake")
        check("... and that head's bones are left alone, a hand edit included",
              np.allclose(tuple(vb.location), edited, atol=1e-7), f"{tuple(vb.location)} vs {edited}")

        u, v = two(("U3", "V3"))                        # V baked first, then U's head mesh moved to it
        u_head = XU._head_mesh(u)
        XU._set_raw(u, {})
        neutral = shape_values(u_head)
        r = bpy.ops.mfb.bake_rig(armature=v.name)
        G.start(u, pose_ui.working_dna(u, "head"), 0)
        pose(u, smile)
        u_head.parent = v
        G.stop(u)
        check("... one moved to a head baked before, which its bake doesn't have, gets back what it had",
              r == {"FINISHED"} and np.allclose(shape_values(u_head), neutral, atol=1e-6),
              f"max {shape_values(u_head).max():.2f}")

        w, _ = two(("W2", "Y2"))                        # a preview on a baked character (a file saved by an earlier
        w_head = XU._head_mesh(w)                       # version may hold both), its controls changed since the bake
        sc = bpy.context.scene
        sc.frame_end = 5                                # the smile keyed 0 at frame 1, 1 at frame 5, baked 1-5
        pose(w, smile)
        attr = rig.raw_attr_name(dna.definition.raw_control_names[smile])
        root = w.pose.bones[rig.FACE_ROOT]
        for f, val in ((1, 0.0), (5, 1.0)):
            root[attr] = val
            root.keyframe_insert(f'["{attr}"]', frame=f, group=rig.FACE_ROOT)
        sc.frame_set(3)
        r = bpy.ops.mfb.bake_rig(armature=w.name)
        shown = shape_values(w_head)                    # the bake, at frame 3
        G.start(w, pose_ui.working_dna(w, "head"), GAME)
        with rig.handlers_paused():
            XU._set_raw(w, {})                          # no run while baked: the raw controls alone
        prop = bpy.data.objects.new("Keyed", None)      # another object's keyed value, edited by hand
        bpy.context.scene.collection.objects.link(prop)
        prop["v"] = 0.0
        prop.keyframe_insert('["v"]', frame=1)
        prop["v"] = 0.5
        st = bpy.context.scene.mfb_expr
        st.armature = w
        st.game_lod = 0
        moved = G.preview_lod(w)
        r2 = bpy.ops.mfb.expr_game_lod_preview()
        check("on a baked character the game LOD slider doesn't restart the preview, and Preview ends it",
              r == {"FINISHED"} and moved == GAME and r2 == {"FINISHED"} and not G.previewing(w), f"{moved}, {r2}")
        after = shape_values(w_head)
        kept = prop["v"]
        sc.frame_set(3)                                 # what playback shows at this frame
        played = shape_values(w_head)
        check("... the face shows what it showed as the preview started, the bake, not the controls, and another "
              "object's unkeyed edit stays", r == {"FINISHED"} and np.allclose(after, shown, atol=1e-5)
              and np.allclose(played, shown, atol=1e-5) and 0.05 < shown.max() < 0.95 and abs(kept - 0.5) < 1e-6,
              f"max change {np.abs(after - shown).max():.2f}, bake max {shown.max():.2f}, kept {kept}")
        check("... but Preview doesn't start one", refused(bpy.ops.mfb.expr_game_lod_preview) and not G.previewing(w))
except Exception:
    traceback.print_exc()
    results.append(False)

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
