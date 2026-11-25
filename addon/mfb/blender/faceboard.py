"""Face board: one knob bone per GUI control, moved within its range to drive RigLogic.

Two drawings:
- Epic's board (build_faceboard_epic), read from the user's own MetaHuman for Maya when the add-on's
  preferences point at it (core/maya_board.py): the board they know from Maya, with its slanted
  sliders and knob shapes.
- Our own drawing (build_faceboard, core/board_layout.py): a face with each knob over the part of
  the face it moves, panels for the mouth shapes beside it, and a second head for the fine tweaker
  controls. Used when Epic's board isn't available.

A knob's local X moves `.tx` controls and its local Y moves `.ty` controls; a Limit Location
constraint keeps it in range. Each GUI control has its own unit (Blender distance per control unit),
since Epic's sliders differ in length.
"""
from __future__ import annotations

from collections import OrderedDict

import bpy
import numpy as np
from mathutils import Vector

from ..core import board_layout
from .ctx import set_mode

PROP_BOARD = "mfb_faceboard"
PROP_GUI_MAP = "mfb_gui_map"     # list of [bone index, axis] per GUI control
PROP_UNIT = "mfb_board_unit"     # one unit for the whole board (our drawing); see PROP_GUI_UNITS
PROP_GUI_UNITS = "mfb_gui_units" # Blender distance per control unit, per GUI control (Epic's board)
PROP_STYLE = "mfb_board_style"   # "epic" or "builtin"
EPIC_SCALE = 0.01                # Blender metres per Maya centimetre: the board at Maya's own size


def _split(gui_name: str) -> tuple[str, int]:
    """'CTRL_L_brow_down.ty' -> ('CTRL_L_brow_down', 1); tx -> 0, ty -> 1."""
    obj, _, attr = gui_name.rpartition(".")
    if not obj:
        return gui_name, 1
    return obj, 0 if attr.lower().endswith("x") else 1


def _circle_widget(name: str, radius: float = 1.0) -> bpy.types.Object:
    existing = bpy.data.objects.get(name)
    if existing:
        return existing
    angles = np.linspace(0, 2 * np.pi, 17)[:-1]
    verts = [(radius * np.cos(a), radius * np.sin(a), 0.0) for a in angles]
    edges = [(i, (i + 1) % len(verts)) for i in range(len(verts))]
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, edges, [])
    return bpy.data.objects.new(name, me)


def _labels_mesh(name: str, labels) -> bpy.types.Mesh:
    """All board labels as one filled mesh: one object, so Blender draws one parent line, not one per label.

    labels: (text, position in board space, size, centred).
    """
    import bmesh
    from mathutils import Matrix
    bm = bmesh.new()
    for text, pos, size, centred in labels:
        cu = bpy.data.curves.new("_mfb_label", "FONT")
        cu.body = text
        cu.size = size
        cu.align_x = "CENTER" if centred else "LEFT"
        tmp = bpy.data.objects.new("_mfb_label", cu)
        try:
            me = bpy.data.meshes.new_from_object(tmp)
            me.transform(Matrix.Translation(pos) @ Matrix.Rotation(np.pi / 2, 4, "X"))
            bm.from_mesh(me)
            bpy.data.meshes.remove(me)
        finally:
            bpy.data.objects.remove(tmp)
            bpy.data.curves.remove(cu)
    out = bpy.data.meshes.new(name)
    bm.to_mesh(out)
    bm.free()
    mat = bpy.data.materials.get("MFB_board_labels") or bpy.data.materials.new("MFB_board_labels")
    mat.diffuse_color = (0.85, 0.85, 0.85, 1.0)
    out.materials.append(mat)
    return out


def build_faceboard(name: str, gui_names: list[str], gui_min: np.ndarray, gui_max: np.ndarray,
                    collection: bpy.types.Collection, origin: Vector, unit: float = 0.006) -> bpy.types.Object:
    """Create the board armature, a mesh with the knob range frames and the board drawing, and labels.

    unit: Blender distance for one control unit (knob travel from 0 to 1). The board's top left
    corner is at `origin`; it stands in the XZ plane, facing -Y like the character.
    """
    # group attributes by control object, keep DNA order
    controls: "OrderedDict[str, dict]" = OrderedDict()
    for i, g in enumerate(gui_names):
        obj, axis = _split(g)
        c = controls.setdefault(obj, {"axes": {}})
        c["axes"][axis] = (i, float(gui_min[i]), float(gui_max[i]))
    ranges = {obj: {ax: (lo, hi) for ax, (_, lo, hi) in c["axes"].items()} for obj, c in controls.items()}
    lay = board_layout.layout(ranges)
    bx0, _, _, by1 = board_layout.bounds(lay, ranges)

    def to_board(x: float, y: float) -> Vector:
        return Vector(((x - bx0) * unit, 0.0, (y - by1) * unit))

    placements = {obj: to_board(*lay.knobs[obj]) for obj in controls}

    arm_data = bpy.data.armatures.new(name)
    arm_data.display_type = "WIRE"
    arm_data.show_bone_colors = True
    board = bpy.data.objects.new(name, arm_data)
    board.location = origin
    collection.objects.link(board)
    board.show_in_front = True
    widget = _circle_widget("WGT_mfb_knob", 0.45)

    vl = bpy.context.view_layer
    prev = vl.objects.active
    vl.objects.active = board
    set_mode(board, "EDIT")
    order = []
    try:
        for obj, pos in placements.items():
            eb = arm_data.edit_bones.new(obj)
            eb.head = pos
            eb.tail = pos + Vector((0.0, 0.0, unit))   # bone Y = world +Z, bone X = world +X
            eb.roll = 0.0
            order.append(obj)
    finally:
        set_mode(board, "OBJECT")
        vl.objects.active = prev

    gui_map = [[-1, 1] for _ in gui_names]
    verts, edges = [], []

    def polyline(points):
        base = len(verts)
        verts.extend(points)
        edges.extend((base + k, base + k + 1) for k in range(len(points) - 1))

    for b_index, obj in enumerate(order):
        pb = board.pose.bones[obj]
        pb.custom_shape = widget
        pb.custom_shape_scale_xyz = (1.0, 1.0, 1.0)
        pb.color.palette = "THEME09"                     # yellow knobs
        pb.bone.color.palette = "THEME09"
        pb.lock_location = (0 not in controls[obj]["axes"], 1 not in controls[obj]["axes"], True)
        pb.lock_rotation = (True, True, True); pb.lock_rotation_w = True
        pb.lock_scale = (True, True, True)
        lim = pb.constraints.new("LIMIT_LOCATION")
        lim.owner_space = "LOCAL"
        lim.use_transform_limit = True
        lo = [0.0, 0.0]; hi = [0.0, 0.0]
        for axis, (gi, gmin, gmax) in controls[obj]["axes"].items():
            gui_map[gi] = [b_index, axis]
            lo[axis], hi[axis] = gmin * unit, gmax * unit
        lim.use_min_x = lim.use_max_x = lim.use_min_y = lim.use_max_y = lim.use_min_z = lim.use_max_z = True
        lim.min_x, lim.max_x = lo[0], hi[0]
        lim.min_y, lim.max_y = lo[1], hi[1]
        lim.min_z = lim.max_z = 0.0

    # range frames (board space: bone X -> world X, bone Y -> world Z) and the drawing
    for obj, (x0, x1, y0, y1) in board_layout.frames(lay, ranges).items():
        polyline([to_board(x0, y0), to_board(x1, y0), to_board(x1, y1), to_board(x0, y1), to_board(x0, y0)])
    for line in lay.lines:
        polyline([to_board(x, y) for x, y in line])
    frame_me = bpy.data.meshes.new(f"{name}_frames")
    frame_me.from_pydata([tuple(v) for v in verts], edges, [])
    frames = bpy.data.objects.new(f"{name}_frames", frame_me)
    frames.parent = board
    frames.hide_select = True
    frames.display_type = "WIRE"
    collection.objects.link(frames)

    labels = _labels_mesh(f"{name}_labels", [(text, to_board(x, y - size * 0.7), size * unit, centred)
                                             for text, x, y, size, centred in lay.labels])
    lab = bpy.data.objects.new(f"{name}_labels", labels)
    lab.parent = board
    lab.hide_select = True
    collection.objects.link(lab)

    board[PROP_GUI_MAP] = [v for pair in gui_map for v in pair]
    board[PROP_UNIT] = unit
    board[PROP_STYLE] = "builtin"
    return board


# ----------------------------------------------------------------------------- Epic's board


def maya_board_file() -> str:
    """head_gui.ma from the MetaHuman for Maya folder set in the add-on's preferences, or ""."""
    import sys
    from pathlib import Path
    from .menu import _prefs
    prefs = _prefs()
    folder = (getattr(prefs, "maya_folder", "") or "").strip() if prefs else ""
    if not folder:
        return ""
    root = Path(bpy.path.abspath(folder))
    if not root.exists():
        return ""
    if root.is_file():
        return str(root) if root.suffix.lower() == ".ma" else ""
    found = list(root.rglob("head_gui.ma"))
    # MetaHuman for Maya ships one per platform and rig version: prefer MH.6 and this platform
    here = "Windows" if sys.platform.startswith("win") else "Linux"
    found.sort(key=lambda p: ("MH.6" not in p.parts, here not in p.parts, str(p)))
    return str(found[0]) if found else ""


def _knob_mesh(name: str, parts, to_bone) -> bpy.types.Object:
    """One mesh from a knob's Maya meshes, in the bone's rest space (a custom shape)."""
    verts, faces, edges = [], [], []
    for md in parts:
        base = len(verts)
        verts.extend(tuple(to_bone(v)) for v in md.verts)
        faces.extend([base + i for i in f] for f in md.faces if len(f) >= 3)
        if not md.faces:
            edges.extend((base + a, base + b) for a, b in md.edges)
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, edges, faces)
    return bpy.data.objects.new(name, me)


# Epic's frames drawn without their outer line: the TWEAKERS head's frame (its small tab stays)
NO_OUTLINE = {"FRM_faceAndEyesAimFollowHeadGUI"}
LINE_WIDTH = 0.03               # cm, as Epic's frame lines
# a small frame round the face GUI / eye aim follow head switches instead, with the grey tab inside it
# resting on its bottom line, as on the main board: (parts, margin left, bottom, right, top in cm)
BOXED = [({"TEXT_faceGUIfollowHead", "TEXT_eyesAimFollowHead", "FRM_faceGUIfollowHead", "FRM_eyesAimFollowHead",
           "CTRL_faceAndEyesAimFollowHeadGUI"}, (0.35, LINE_WIDTH, 0.35, 0.35))]


def _long_strip(points: np.ndarray, length: float = 3.0) -> bool:
    """A face of a frame's outline: a thin strip longer than `length` cm."""
    ext = points.max(axis=0)[:2] - points.min(axis=0)[:2]
    return ext.max() > length and ext.min() < 0.1


def _material(name: str, colour) -> bpy.types.Material:
    """A flat colour in every viewport mode: Solid's Material colour reads diffuse_color, its Texture
    colour reads the active image (a one-pixel image here), and Material Preview the node tree."""
    mat = bpy.data.materials.get(name)
    if mat is not None:
        return mat
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = colour
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    bsdf = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = colour
        bsdf.inputs["Roughness"].default_value = 1.0
    img = bpy.data.images.new(f"{name}_colour", 1, 1)
    img.pixels.foreach_set([c ** (1 / 2.2) for c in colour[:3]] + [1.0])     # an sRGB image
    img.pack()
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = img
    nodes.active = tex
    return mat


def build_faceboard_epic(name: str, gui_names: list[str], gui_min: np.ndarray, gui_max: np.ndarray,
                         collection: bpy.types.Collection, origin: Vector, ma_path: str) -> bpy.types.Object:
    """The board from Epic's head_gui.ma: its drawing, and a bone per knob where Epic puts it.

    The board stands in the XZ plane facing -Y like the character, top left corner at `origin`.
    GUI controls the file doesn't have get a plain knob in a column to its right.
    """
    from ..core.maya_board import read_board
    epic = read_board(ma_path)
    s = EPIC_SCALE
    # the board's top left corner (its origin) as drawn: without the outlines left out (NO_OUTLINE)
    kept = [m.verts if m.name not in NO_OUTLINE else
            m.verts[[i for f in m.faces if not _long_strip(m.verts[f]) for i in f]] for m in epic.drawing]
    pts = np.concatenate([k for k in kept if len(k)] or [np.zeros((1, 3))])
    x0, y1, z0 = pts[:, 0].min(), pts[:, 1].max(), pts[:, 2].min()

    def to_board(p) -> Vector:          # Maya (x right, y up, z toward the viewer) -> board space
        return Vector(((p[0] - x0) * s, -(p[2] - z0) * s, (p[1] - y1) * s))

    def direction(d) -> Vector:
        return Vector((d[0] * s, -d[2] * s, d[1] * s))

    controls: "OrderedDict[str, dict]" = OrderedDict()
    for i, g in enumerate(gui_names):
        obj, axis = _split(g)
        controls.setdefault(obj, {"axes": {}})["axes"][axis] = (i, float(gui_min[i]), float(gui_max[i]))

    arm_data = bpy.data.armatures.new(name)
    arm_data.display_type = "WIRE"
    arm_data.show_bone_colors = True
    board = bpy.data.objects.new(name, arm_data)
    board.location = origin
    collection.objects.link(board)
    board.show_in_front = True

    # each knob: its rest position, and its slider's axes (the knob's parent in Maya) as bone X and Y
    width = (pts[:, 0].max() - x0) * s
    spare = 0
    frames = {}
    for obj in controls:
        c = epic.controls.get(obj)
        if c is not None:
            xa, ya = direction(c.frame[:3, 0]), direction(c.frame[:3, 1])
            head = to_board(c.rest[:3, 3])
        else:
            xa, ya = Vector((0.006, 0.0, 0.0)), Vector((0.0, 0.0, 0.006))
            head = Vector((width + 0.03, 0.0, -0.02 - 0.03 * spare))
            spare += 1
        frames[obj] = (head, xa, ya, c)

    vl = bpy.context.view_layer
    prev = vl.objects.active
    vl.objects.active = board
    set_mode(board, "EDIT")
    order = []
    try:
        for obj, (head, xa, ya, _) in frames.items():
            yn = ya.normalized()
            xn = (xa - xa.dot(yn) * yn).normalized()
            eb = arm_data.edit_bones.new(obj)
            eb.head = head
            eb.tail = head + yn * 0.01
            eb.align_roll(xn.cross(yn))               # bone Z = X x Y, so bone X follows the slider's X
            order.append(obj)
    finally:
        set_mode(board, "OBJECT")
        vl.objects.active = prev

    widget = _circle_widget("WGT_mfb_knob", 0.45)
    gui_map = [[-1, 1] for _ in gui_names]
    gui_units = [0.006] * len(gui_names)
    for b_index, obj in enumerate(order):
        head, xa, ya, c = frames[obj]
        pb = board.pose.bones[obj]
        if c is not None and c.shape:
            inv = arm_data.bones[obj].matrix_local.inverted()
            pb.custom_shape = _knob_mesh(f"WGT_{name}_{obj}", c.shape, lambda v: inv @ to_board(v))
            pb.use_custom_shape_bone_size = False
        else:
            pb.custom_shape = widget
            pb.custom_shape_scale_xyz = (0.6, 0.6, 0.6)        # the plain knob, at bone length 0.01
        pb.color.palette = "THEME09"
        pb.bone.color.palette = "THEME09"
        pb.lock_location = (0 not in controls[obj]["axes"], 1 not in controls[obj]["axes"], True)
        pb.lock_rotation = (True, True, True); pb.lock_rotation_w = True
        pb.lock_scale = (True, True, True)
        lim = pb.constraints.new("LIMIT_LOCATION")
        lim.owner_space = "LOCAL"
        lim.use_transform_limit = True
        lo = [0.0, 0.0]; hi = [0.0, 0.0]
        units = (xa.length, ya.length)
        for axis, (gi, gmin, gmax) in controls[obj]["axes"].items():
            gui_map[gi] = [b_index, axis]
            gui_units[gi] = units[axis]
            lo[axis], hi[axis] = gmin * units[axis], gmax * units[axis]
        lim.use_min_x = lim.use_max_x = lim.use_min_y = lim.use_max_y = lim.use_min_z = lim.use_max_z = True
        lim.min_x, lim.max_x = lo[0], hi[0]
        lim.min_y, lim.max_y = lo[1], hi[1]
        lim.min_z = lim.max_z = 0.0

    # the drawing: frames, outlines and labels as one mesh, Epic's yellow labels in yellow; knobs of
    # controls this rig doesn't have are drawn greyed, as they don't move anything here
    verts, faces, edges, mat_index = [], [], [], []
    # unused knobs (Epic's switches) are drawn where the file stores them
    unused = [(md, c.stored) for cname, c in epic.controls.items() if cname not in controls for md in c.shape]
    for md, kind, m in [(m, 0, None) for m in epic.drawing] + [(m, 2, st) for m, st in unused]:
        base = len(verts)
        pts3 = md.verts if m is None else (m @ np.c_[md.verts, np.ones(len(md.verts))].T).T[:, :3]
        verts.extend(tuple(to_board(v)) for v in pts3)
        k = 1 if (kind == 0 and md.colour == 17) else kind
        for f in md.faces:
            if md.name in NO_OUTLINE and _long_strip(md.verts[f]):
                continue
            if len(f) >= 3:
                faces.append([base + i for i in f])
                mat_index.append(k)
        if not md.faces:
            edges.extend((base + a, base + b) for a, b in md.edges)
    # a frame of our own round the parts listed in BOXED (Epic's line width, with margins)
    for parts, (ml, mb, mr, mt) in BOXED:
        found = [m.verts for m in epic.drawing if m.name in parts]
        if not found:
            continue
        p = np.concatenate(found)
        (bx0, by0, z), (bx1, by1) = p.min(axis=0), p.max(axis=0)[:2]
        bx0, by0, bx1, by1 = bx0 - ml, by0 - mb, bx1 + mr, by1 + mt
        w = LINE_WIDTH
        for x0_, y0_, x1_, y1_ in ((bx0, by0, bx1, by0 + w), (bx0, by1 - w, bx1, by1),
                                   (bx0, by0, bx0 + w, by1), (bx1 - w, by0, bx1, by1)):
            base = len(verts)
            verts.extend(tuple(to_board((x, y, z))) for x, y in ((x0_, y0_), (x1_, y0_), (x1_, y1_), (x0_, y1_)))
            faces.append([base, base + 1, base + 2, base + 3])
            mat_index.append(0)
    me = bpy.data.meshes.new(f"{name}_drawing")
    me.from_pydata(verts, edges, faces)
    me.materials.append(_material("MFB_board_lines", (0.02, 0.02, 0.02, 1.0)))
    me.materials.append(_material("MFB_board_yellow", (0.9, 0.7, 0.05, 1.0)))
    me.materials.append(_material("MFB_board_unused", (0.3, 0.3, 0.3, 1.0)))
    if mat_index:
        me.polygons.foreach_set("material_index", mat_index)
    me.update()
    drawing = bpy.data.objects.new(f"{name}_drawing", me)
    drawing.parent = board
    drawing.hide_select = True
    drawing.show_wire = True               # crisp black outlines: Epic's lines are thin strips
    collection.objects.link(drawing)

    board[PROP_GUI_MAP] = [v for pair in gui_map for v in pair]
    board[PROP_GUI_UNITS] = gui_units
    board[PROP_UNIT] = float(np.median(gui_units))
    board[PROP_STYLE] = "epic"
    board["mfb_board_source"] = ma_path
    print(f"[mfb] Face board from {ma_path}: {len(order) - spare} knobs on the board, "
          f"{spare} beside it, {len(unused)} unused knob shapes")
    return board


def _units(board: bpy.types.Object, count: int) -> np.ndarray:
    if PROP_GUI_UNITS in board:
        return np.asarray(board[PROP_GUI_UNITS], np.float32)
    return np.full(count, float(board[PROP_UNIT]), np.float32)


def read_gui(board: bpy.types.Object) -> np.ndarray:
    flat = np.asarray(board[PROP_GUI_MAP], dtype=np.int64).reshape(-1, 2)
    unit = _units(board, len(flat))
    locs = np.zeros(len(board.pose.bones) * 3, np.float32)
    board.pose.bones.foreach_get("location", locs)
    locs = locs.reshape(-1, 3)
    gui = np.zeros(len(flat), np.float32)
    ok = flat[:, 0] >= 0
    gui[ok] = locs[flat[ok, 0], flat[ok, 1]] / unit[ok]
    return gui


def write_gui(board: bpy.types.Object, gui: np.ndarray) -> None:
    flat = np.asarray(board[PROP_GUI_MAP], dtype=np.int64).reshape(-1, 2)
    unit = _units(board, len(flat))
    locs = np.zeros(len(board.pose.bones) * 3, np.float32)
    board.pose.bones.foreach_get("location", locs)
    locs = locs.reshape(-1, 3)
    ok = flat[:, 0] >= 0
    locs[flat[ok, 0], flat[ok, 1]] = np.asarray(gui, np.float32)[ok] * unit[ok]
    board.pose.bones.foreach_set("location", locs.ravel())
