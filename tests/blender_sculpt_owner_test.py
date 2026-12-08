"""Headless test: Apply Sculpt uses the sculpt mesh made for the character selected in the Expression Editor.

blender -b --factory-startup --python tests/blender_sculpt_owner_test.py -- <head_with_blendshapes.dna> <out_dir>

Two characters, A and B, in one file, each with a sculpt mesh from Sculpt Expression. A's sculpt mesh comes first
in the scene, so taking the first sculpt mesh found would apply A's sculpt to B.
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
from mfb.blender import expression_ui as XU, game_lod as G  # noqa: E402
from mfb.blender.assemble import AssembleOptions, assemble  # noqa: E402
from mfb.core import expression as X  # noqa: E402

head_path, out = sys.argv[sys.argv.index("--") + 1:][:2]
out = Path(out)
out.mkdir(parents=True, exist_ok=True)
reset_scene()
bpy.ops.wm.save_as_mainfile(filepath=str(out / "sculpt_owner_test.blend"))
mfb.register()
st = bpy.context.scene.mfb_expr
results = []


def check(label, cond, detail=""):
    results.append(bool(cond))
    print(f"[{'PASS' if cond else 'FAIL'}] {label}{' - ' + detail if detail else ''}")


def select(arm, expression="jawOpen"):
    st.armature = arm
    bpy.ops.mfb.expr_refresh()
    st.expr_index = [e.name for e in st.expressions].index(expression)


def sculpt_for(arm, expression="jawOpen"):
    """Sculpt Expression on this character, the sculpt mesh nudged so applying it changes the shape."""
    select(arm, expression)
    before = set(bpy.context.scene.objects)
    bpy.ops.mfb.expr_sculpt()
    sculpt = next(o for o in bpy.context.scene.objects if o not in before)
    sculpt.data.vertices[0].co.y -= 0.002
    return sculpt


def apply(arm, expression="jawOpen"):
    """Apply Sculpt with this character selected: None if it ran, else the error it gave."""
    select(arm, expression)
    try:
        bpy.ops.mfb.expr_apply_sculpt()
    except RuntimeError as exc:
        return str(exc)
    return None


def alive(obj):
    try:
        return obj is not None and bpy.data.objects.get(obj.name) == obj
    except ReferenceError:                              # removed
        return False


try:
    arms = {k: assemble(AssembleOptions(head_dna=head_path, name=k, materials=False))["armatures"]["head"]
            for k in ("A", "B")}
    a_sculpt = sculpt_for(arms["A"])
    b_sculpt = sculpt_for(arms["B"])
    check("A's sculpt mesh comes first in the scene",
          [o for o in bpy.context.scene.objects if "mfb_sculpt_for" in o][0] == a_sculpt)
    check("each sculpt mesh names its character",
          a_sculpt.get(G.SCULPT_RIG) == arms["A"] and b_sculpt.get(G.SCULPT_RIG) == arms["B"])

    err = apply(arms["B"])
    check("Apply Sculpt with B selected runs", err is None, err or "")
    check("it used B's sculpt mesh", not alive(b_sculpt))
    check("and left A's sculpt mesh alone", alive(a_sculpt))
    a_dna_path = arms["A"]["mfb_head_dna"]
    check("A's DNA is untouched (no working copy yet)", Path(a_dna_path).resolve() == Path(head_path).resolve(),
          a_dna_path)

    err = apply(arms["B"])
    check("with no sculpt mesh of its own, B gets an error, not A's sculpt",
          err is not None and "No sculpt mesh for B" in err and alive(a_sculpt), err or "ran")

    err = apply(arms["A"])
    check("Apply Sculpt with A selected uses A's sculpt mesh", err is None and not alive(a_sculpt), err or "")

    # a sculpt mesh made before sculpts recorded their character: with two heads, nobody's
    legacy = sculpt_for(arms["A"])
    del legacy[G.SCULPT_RIG]
    err = apply(arms["B"])
    check("with two heads, a sculpt mesh that doesn't say whose it is isn't applied", err is not None and alive(legacy),
          err or "ran")
    bpy.data.objects.remove(legacy)

    # two sculpt meshes for one character: the active one, else the selected expression's
    first = sculpt_for(arms["B"], "jawOpen")
    second = sculpt_for(arms["B"], "jawOpen")
    bpy.context.view_layer.objects.active = second
    err = apply(arms["B"])
    check("of two sculpt meshes, the active one is applied", err is None and alive(first) and not alive(second),
          err or "")
    bpy.context.view_layer.objects.active = arms["B"]
    other = next(e.name for e in st.expressions if not e.is_psd and e.name != "jawOpen")
    second = sculpt_for(arms["B"], other)
    bpy.context.view_layer.objects.active = arms["B"]
    err = apply(arms["B"], other)
    check("else the one made for the selected expression", err is None and alive(first) and not alive(second),
          err or "")
    second = sculpt_for(arms["B"], other)
    bpy.context.view_layer.objects.active = arms["B"]
    select(arms["B"], next(e.name for e in st.expressions if not e.is_psd and e.name not in ("jawOpen", other)))
    try:
        bpy.ops.mfb.expr_apply_sculpt()
        err = None
    except RuntimeError as exc:
        err = str(exc)
    check("with neither, it asks which one", err is not None and "2 sculpt meshes" in err and alive(first)
          and alive(second), err or "ran")
    bpy.data.objects.remove(first)
    bpy.data.objects.remove(second)

    # a game LOD 0 preview while B's head is hidden for sculpting builds a LOD 0 head of its own, which ending the
    # preview deletes: Apply Sculpt must read B's assembled head
    b_arm = arms["B"]
    b_head = XU._head_mesh(b_arm)
    sculpt = sculpt_for(b_arm)
    G.start(b_arm, XU._dna(b_arm), 0)
    temp = [o for o in b_arm.children if G.PROP_BUILT in o and o.data.name.startswith("head_lod0_mesh")]
    if temp:
        temp[0].name = "!temp_head"                     # first among the armature's children
    first_head = next(o for o in b_arm.children if o.type == "MESH" and o.data.name.startswith("head_lod0_mesh"))
    check("a LOD 0 preview built a head of its own, first among B's children", temp and first_head == temp[0])
    check("the head the Expression Editor edits is the assembled one", XU._head_mesh(b_arm) == b_head)
    err = apply(b_arm)
    check("Apply Sculpt during that preview reads the assembled head", err is None and not alive(sculpt)
          and alive(b_head) and not G.previewing(b_arm), err or "")

    def jaw_delta():
        dna = XU._dna(b_arm)
        jaw = next(c for c, e in X.expression_graph(dna).items() if e.name == "jawOpen")
        return X.target_delta(dna, int(b_head["mfb_mesh_index"]), X.channels_for(dna, jaw)[0]).copy()

    # a modifier that changes the head's vertex count: the posed head no longer matches the sculpt
    for o in G.sculpts(b_arm, bpy.context.scene.objects):   # whatever the case above left
        bpy.data.objects.remove(o)
    b_head.hide_set(False)
    sculpt = sculpt_for(b_arm)
    was = jaw_delta()
    subd = b_head.modifiers.new("subd", "SUBSURF")
    subd.levels = 1
    err = apply(b_arm)
    b_head.modifiers.remove(subd)
    check("a head whose modifiers change its vertex count is refused, nothing changed",
          err is not None and "changes its vertex count" in err and alive(sculpt)
          and np.array_equal(was, jaw_delta()), err or "ran")
    # one whose count changes only in the expression's pose: Apply Sculpt checks the posed head too
    evaluated = XU._evaluated_coords
    XU._evaluated_coords = lambda context, obj: evaluated(context, obj)[:1]
    try:
        err = apply(b_arm)
    finally:
        XU._evaluated_coords = evaluated
    check("a head whose vertex count changes in the expression's pose is refused, nothing changed",
          err is not None and "changes its vertex count" in err and alive(sculpt)
          and np.array_equal(was, jaw_delta()), err or "ran")
except Exception:
    traceback.print_exc()
    results.append(False)

print(f"\n{sum(results)}/{len(results)} checks passed")
