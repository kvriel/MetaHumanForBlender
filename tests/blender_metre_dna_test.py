"""Headless test of DNA files whose translation unit is the metre.

blender -b --factory-startup --python tests/blender_metre_dna_test.py -- <head.dna> <out_dir> [<body.dna>]

MetaHuman DNA files are in centimetres. This test writes a copy of a head in metres (its joint translations and mesh
positions divided by 100, its descriptor's translation unit set to metres), then assembles both files, in Metres and
in Centimetres: the copy must give the same skeleton (bone positions and lengths) and the same meshes as the
original, in either unit, and the live rig and Export DNA geometry must convert at the scale the copy was built at.
With a body DNA (in centimetres), it also builds the combined skeleton of the body and each head. It also checks the
scale Space gives for each DNA unit and assembly unit.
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
from mfb.blender import pose_ui, rig  # noqa: E402
from mfb.blender.assemble import AssembleOptions, assemble  # noqa: E402
from mfb.core.space import Space  # noqa: E402
from mfb.dna.reader import read_dna  # noqa: E402
from mfb.dna.writer import write_dna  # noqa: E402

args = sys.argv[sys.argv.index("--") + 1:]
head_path, out = args[:2]
body_path = args[2] if len(args) > 2 else None
out = Path(out); out.mkdir(parents=True, exist_ok=True)
results = []


def check(label, cond, detail=""):
    results.append(bool(cond))
    print(f"[{'PASS' if cond else 'FAIL'}] {label}{' - ' + detail if detail else ''}")


def metre_copy(path, dest) -> Path:
    """The DNA with its translations in metres: joint translations and mesh positions / 100, unit "m"."""
    dna = read_dna(path)
    assert dna.descriptor.translation_unit == "cm", dna.descriptor.translation_unit
    d = dna.definition
    d.neutral_translations = np.asarray(d.neutral_translations, np.float32) / 100.0
    for mesh in dna.meshes:
        if mesh is not None:
            mesh.positions = np.asarray(mesh.positions, np.float32) / 100.0
    dna.descriptor.translation_unit_id = 1                  # ("cm", "m")
    return write_dna(dna, dest)


def skeleton(arm):
    """Bone heads and lengths, by bone name, in Blender units."""
    bones = sorted(arm.data.bones, key=lambda b: b.name)
    heads = np.float64([b.head_local for b in bones])
    tails = np.float64([b.tail_local for b in bones])
    return heads, np.linalg.norm(tails - heads, axis=1)


def build(path, metres):
    """Assemble a head (LOD 0, no blend shapes, materials or face board): bone heads and lengths, the head's
    vertices, in Blender units, and the armature and head mesh."""
    reset_scene()
    res = assemble(AssembleOptions(head_dna=str(path), name="H", lods={0}, blend_shapes=False, materials=False,
                                   face_board=False, metres=metres))
    arm = res["armatures"]["head"]
    head = min((o for o in res["meshes"] if "mfb_mesh_index" in o), key=lambda o: int(o["mfb_mesh_index"]))
    co = np.zeros(len(head.data.vertices) * 3, np.float64)
    head.data.vertices.foreach_get("co", co)
    return (*skeleton(arm), co.reshape(-1, 3)), arm, head


def build_combined(path, metres):
    """The body and this head on one skeleton, without meshes: bone heads and lengths, in Blender units."""
    reset_scene()
    res = assemble(AssembleOptions(head_dna=str(path), body_dna=str(body_path), name="B", lods={0},
                                   mesh_filter=set(), blend_shapes=False, materials=False, face_board=False,
                                   body_rig=False, metres=metres))
    assert res["armatures"]["head"] is res["armatures"]["body"], "the skeletons were not combined"
    return skeleton(res["armatures"]["head"]) + (res["armatures"]["head"],)


try:
    mfb.register()
    axes = ("left", "up", "front")
    scales = {(u, m): Space(axes, u, m).s for u in ("cm", "m") for m in (True, False)}
    check("Space: Blender units per DNA unit, for each DNA unit in Metres and in Centimetres",
          np.allclose([scales[("cm", True)], scales[("m", True)], scales[("cm", False)], scales[("m", False)]],
                      [0.01, 1.0, 1.0, 100.0]), str(scales))
    copy = metre_copy(head_path, out / "head_in_metres.dna")
    for metres, unit in ((True, "Metres"), (False, "Centimetres")):
        size = 1.0 if metres else 100.0                     # Blender units per metre
        ref_heads, ref_lengths, ref_co = build(head_path, metres)[0]
        (heads, lengths, co), arm, head = build(copy, metres)
        spread = float(np.ptp(ref_heads, axis=0).max())
        check(f"{unit}: a metre DNA gives the skeleton a centimetre DNA gives",
              spread > 0.3 * size and np.abs(heads - ref_heads).max() < 1e-5 * size,
              f"largest bone offset {np.abs(heads - ref_heads).max():.6f}, skeleton spans {spread:.3f}")
        check(f"{unit}: and the same bone lengths",
              np.allclose(lengths, ref_lengths, rtol=1e-3, atol=1e-6 * size),
              f"{lengths.min():.5f} to {lengths.max():.5f}, {ref_lengths.min():.5f} to {ref_lengths.max():.5f}")
        check(f"{unit}: and the same head mesh", co.shape == ref_co.shape and np.abs(co - ref_co).max() < 1e-5 * size,
              f"largest vertex offset {np.abs(co - ref_co).max():.6f}")

        # what converts back to the DNA or drives the bones uses the scale the copy was built at
        dna = read_dna(copy)
        built = Space.for_dna(dna, metres).s
        recorded = arm[rig.PROP_METRES]
        del arm[rig.PROP_METRES]                            # a rig assembled before the units were recorded
        scales = (rig.character_space(arm, dna).s, rig.runtime(arm, "head").space.s)
        arm[rig.PROP_METRES] = recorded
        rig.clear_cache()
        scales = (rig.character_space(arm, dna).s, rig.runtime(arm, "head").space.s) + scales
        check(f"{unit}: the live rig and the editors convert at the scale the metre DNA was built at, "
              f"recorded or told by the skeleton", np.allclose(scales, built), f"{scales}, built at {built}")
        mi = int(head["mfb_mesh_index"])
        original = np.array(dna.meshes[mi].positions, np.float64)
        dna.meshes[mi].positions = np.zeros_like(dna.meshes[mi].positions)
        pose_ui.export_geometry(bpy.context, arm, dna)
        written = np.array(dna.meshes[mi].positions, np.float64)
        check(f"{unit}: Export DNA geometry writes the untouched head back as it was, in metres",
              np.abs(written - original).max() < 1e-6, f"largest difference {np.abs(written - original).max():.2e} m, "
              f"head spans {np.ptp(original, axis=0).max():.3f} m")

        if body_path:
            ref_heads, ref_lengths = build_combined(head_path, metres)[:2]
            heads, lengths = build_combined(copy, metres)[:2]
            check(f"{unit}: on the body's skeleton, the metre head gives the bones the centimetre head gives",
                  heads.shape == ref_heads.shape and np.abs(heads - ref_heads).max() < 1e-5 * size
                  and np.allclose(lengths, ref_lengths, rtol=1e-3, atol=1e-6 * size),
                  f"{len(heads)} bones, largest offset {np.abs(heads - ref_heads).max():.6f}, lengths "
                  f"{lengths.min():.5f} to {lengths.max():.5f}, {ref_lengths.min():.5f} to {ref_lengths.max():.5f}")

    # a metre DNA assembled in Centimetres by an earlier version: built at 1 unit per DNA metre, units recorded as
    # centimetres, without the units version. It must keep converting at the scale it was built at.
    arm, head = build(copy, True)[1:]
    check("assembly records the units version", arm.get(rig.PROP_UNITS) == rig.UNITS_VERSION,
          str(arm.get(rig.PROP_UNITS)))
    arm[rig.PROP_METRES] = False
    del arm[rig.PROP_UNITS]
    rig.clear_cache()
    dna = read_dna(copy)
    scales = (rig.character_space(arm, dna).s, rig.runtime(arm, "head").space.s)
    mi = int(head["mfb_mesh_index"])
    original = np.array(dna.meshes[mi].positions, np.float64)
    dna.meshes[mi].positions = np.zeros_like(dna.meshes[mi].positions)
    pose_ui.export_geometry(bpy.context, arm, dna)
    err = np.abs(np.array(dna.meshes[mi].positions, np.float64) - original).max()
    del arm[rig.PROP_METRES]                                # and assembled before the units were recorded
    rig.clear_cache()
    scales += (rig.character_space(arm, dna).s, rig.runtime(arm, "head").space.s)
    check("a metre DNA assembled in Centimetres by an earlier version (1 unit per metre) keeps its scale, with "
          "the units recorded or not, and Export DNA geometry writes its untouched head back as it was",
          np.allclose(scales, 1.0) and err < 1e-6, f"{scales}, largest difference {err:.2e} m")
    if body_path:
        # the same on the body's skeleton, which owns the joints the head shares with it: built here at 100 units per
        # metre, as the centimetre body was by an earlier version in Centimetres, so the skeleton says centimetres
        # while the head's meshes were built at 1 unit per DNA metre
        arm = build_combined(copy, False)[2]
        arm[rig.PROP_METRES] = False
        del arm[rig.PROP_UNITS]
        rig.clear_cache()
        dna = read_dna(copy)
        ratio = rig._skeleton_ratio(arm, dna)
        scales = (rig.character_space(arm, dna).s, rig.runtime(arm, "head").space.s)
        del arm[rig.PROP_METRES]
        rig.clear_cache()
        scales += (rig.character_space(arm, dna).s, rig.runtime(arm, "head").space.s)
        check("on the body's skeleton too, that metre head keeps its scale, with the units recorded or not, "
              "whatever the skeleton measures", ratio > 50 and np.allclose(scales, 1.0),
              f"{scales}, skeleton at {ratio:.1f} units per metre")
except Exception:
    traceback.print_exc()
    check("the suite ran to the end", False, traceback.format_exc().strip().splitlines()[-1])

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
