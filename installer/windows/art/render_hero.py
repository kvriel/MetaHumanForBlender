# Renders the 3D helix artwork behind the Windows installer.
# Run with Blender 4.2+ (Cycles, CPU):
#   blender --background --factory-startup --python installer/windows/art/render_hero.py -- <out.png> [width height]
# make_background.py then grades this render and adds the header into the final background images.
import math
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = argv[0] if argv else "//hero.png"
W = int(argv[1]) if len(argv) > 1 else 1800
H = int(argv[2]) if len(argv) > 2 else 1290

ACCENT = (1.0, 0.20, 0.015)   # pushed past #f0903c, as the AgX view transform desaturates bright emission
scene = bpy.context.scene
for ob in list(bpy.data.objects):
    bpy.data.objects.remove(ob)


def material(name, base, metallic, roughness, emission=None, strength=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*base, 1)
    p.inputs["Metallic"].default_value = metallic
    p.inputs["Roughness"].default_value = roughness
    if emission:
        p.inputs["Emission Color"].default_value = (*emission, 1)
        p.inputs["Emission Strength"].default_value = strength
    return m


def tube(name, points, radius, mat):
    """Poly curve through points, swept with a round bevel."""
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = radius
    cu.bevel_resolution = 6
    cu.use_fill_caps = True
    sp = cu.splines.new("NURBS")
    sp.points.add(len(points) - 1)
    for p, co in zip(sp.points, points):
        p.co = (*co, 1)
    sp.order_u = 4
    sp.use_endpoint_u = True
    sp.resolution_u = 4
    ob = bpy.data.objects.new(name, cu)
    ob.data.materials.append(mat)
    scene.collection.objects.link(ob)
    return ob


# The logo is one turn of a double helix with four rungs (amplitude 5, one turn per 20 units).
# Here it runs for three turns, so it can cross the frame and leave it, like a close-up of the logo.
strand_mat = material("Strand", (0.020, 0.020, 0.024), 1.0, 0.22)
rung_mat = material("Rung", (0.05, 0.03, 0.02), 0.0, 0.4, ACCENT, 2.2)

AMP, PITCH, TURNS = 5.0, 20.0, 3.0
helix = bpy.data.objects.new("Helix", None)
scene.collection.objects.link(helix)
for phase, name in ((0.0, "StrandA"), (math.pi, "StrandB")):
    pts = []
    for i in range(int(TURNS * 48) + 1):
        t = i / 48 * 2 * math.pi
        pts.append((AMP * math.sin(t + phase), t / (2 * math.pi) * PITCH, AMP * math.cos(t + phase)))
    tube(name, pts, 1.0, strand_mat).parent = helix
rungs = int(TURNS * 4)
for i in range(rungs):
    t = (i + 0.5) / 4 * 2 * math.pi
    y = t / (2 * math.pi) * PITCH
    a = Vector((AMP * math.sin(t), y, AMP * math.cos(t)))
    b = Vector((AMP * math.sin(t + math.pi), y, AMP * math.cos(t + math.pi)))
    tube(f"Rung{i}", [tuple(a.lerp(b, k / 3)) for k in range(4)], 0.6, rung_mat).parent = helix

# Centre the helix, then lean it into a diagonal that rises to the right and away from the camera.
helix.location = (0, -TURNS * PITCH / 2, 0)
pivot = bpy.data.objects.new("Pivot", None)
scene.collection.objects.link(pivot)
helix.parent = pivot
pivot.rotation_euler = (math.radians(-20), math.radians(10), math.radians(-52))
pivot.location = (14.0, 1.0, 0.0)

# camera
cam = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
scene.collection.objects.link(cam)
cam.data.lens = 40
cam.location = (0, -8, 62)
cam.rotation_euler = (math.radians(8), 0, 0)
scene.camera = cam


def area(name, loc, size, energy, color, target=(8, 0, 0)):
    li = bpy.data.objects.new(name, bpy.data.lights.new(name, "AREA"))
    li.data.size = size
    li.data.energy = energy
    li.data.color = color
    li.location = loc
    li.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(li)


area("RimWarm", (34, 30, -16), 26, 90000, (1.0, 0.50, 0.18))
area("RimWarm2", (-6, -30, -10), 20, 26000, (1.0, 0.42, 0.12))
area("Key", (-30, -10, 40), 30, 9000, (0.75, 0.80, 1.0))

world = bpy.data.worlds.new("World")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0.004, 0.004, 0.005, 1)
scene.world = world

scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = 128
scene.cycles.use_denoising = True
scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "AgX - Punchy" if "AgX - Punchy" in [
    i.identifier for i in scene.view_settings.bl_rna.properties["look"].enum_items] else "None"
scene.render.resolution_x = W
scene.render.resolution_y = H
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = OUT
bpy.ops.render.render(write_still=True)
