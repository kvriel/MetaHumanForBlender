"""Push Out (Character Assembler > Bind to Body): move the selected garments' vertices that go under the character's
skin back above it, by a gap, their neighbours along with them.

The skin, the measurement and what is given back (the frame, every animated value and unkeyed change, the skin's
visibility) are the Penetration Report's (blender/penetration.py); the maths is core/pushout.py. Over a frame range
each vertex under the skin is moved at its deepest frame: one best-effort pass, and what stays under is reported.

Supported garments, checked before anything changes and again at every sampled frame:
- bound: exactly one modifier on in the viewport, an Armature on the chosen rig that deforms through vertex groups
  only (no envelopes, Preserve Volume, multi-modifier or vertex group mask), none of the bones that deform the
  garment having B-Bone segments or Multiply Vertex Group by Envelope;
- unbound: no modifier on in the viewport, and Frame Range off;
and in both cases no shape keys, no animated or driven vertex positions, no driver reading its geometry, and a mesh
of its own (not shared with other objects, not linked from a library). Anything else is refused, by name, and nothing
is changed.

What Blender makes follow a garment's vertices (an object parented to them, another object's modifier or constraint
on it, Geometry Nodes taking its geometry) follows the push, as it follows any edit of the mesh. Blender itself says
what follows (`_followers`: what it evaluates again when the garments' meshes are tagged): the skin or a rig among it
is refused, at whatever frame the link acts, and so is a driver reading a follower's geometry. And at every sampled
frame, once the copies are tried, once the garments are written and once the report is, the skin, the rigs and the
garments must show exactly as measured, or everything is given back.

The meshes are written once every garment's moves are known, in one undo step. Then the garments are measured
again: the armature's `mfb_penetration_report` is rebuilt from that measurement, like a fresh report, and a
garment carrying the report's colour layer gets it refreshed. If anything fails, before or after the meshes are
written, the garments, the report and the colour layers are given back.
"""
from __future__ import annotations

import contextlib
import hashlib
import re
import traceback

import bpy
import numpy as np
from bpy.props import BoolProperty, FloatProperty, IntProperty, StringProperty

from ..core import penetration as P
from ..core import pushout as U
from . import bind
from . import penetration as PB

MODEL_MM = 0.01            # a garment must show within this of where linear skinning (or its transform) puts it,
MODEL_ULPS = 8             # or within this many float32 steps of the largest coordinate or offset involved
RED_MM = 5.0               # the report's default Red At, for the refreshed colour layer
_CO_PATH = re.compile(r"vertices\[\d+\]\.co")                              # a vertex's position
# An element of an attribute: attributes["name"], attributes[i] or attributes.<property> (active, active_color...),
# then .data[i].<property>
_ATTR_PATH = re.compile(r'(?P<owner>attributes(?:\["(?P<name>(?:[^"\\]|\\.)*)"\]|\[\d+\]|\.\w+))'
                        r'\.data\[\d+\]\.\w+')
_WEIGHT_PATH = re.compile(r"vertices\[\d+\]\.groups\[\d+\]\.weight")       # a vertex group weight


class Refused(PB.Refused):
    """Why Push Out can't run; nothing is changed."""


def _animated_paths(me) -> list[str]:
    """The data paths an F-curve (action, NLA strips) or a driver writes on a mesh."""
    ad = me.animation_data
    if ad is None:
        return []
    actions = [(ad.action, getattr(ad, "action_slot", None))] if ad.action else []
    actions += [(st.action, getattr(st, "action_slot", None)) for t in ad.nla_tracks for st in PB._strips(t.strips)
                if st.action]
    return [d.data_path for d in ad.drivers] + [fc.data_path for a, slot in actions for fc in PB._fcurves(a, slot)]


def _moves_positions(me, path: str) -> bool:
    """Whether an animation path writes vertex positions: a vertex's co, or an element of the position attribute,
    named, by its index or through a property (the active attribute...). A path into an attribute that doesn't exist,
    or to something else than an element's value, writes no position."""
    if _CO_PATH.fullmatch(path):
        return True
    m = _ATTR_PATH.fullmatch(path)
    if m is None:
        return False                                     # not an element's value (an attribute's name, domain...)
    if m["name"] is not None:
        return m["name"].replace('\\"', '"').replace("\\\\", "\\") == "position"
    try:
        attr = me.path_resolve(m["owner"])
    except (ValueError, TypeError):
        return False
    return getattr(attr, "name", None) == "position"


def _invertible(m) -> bool:
    """Whether a 4x4 matrix's linear part can be inverted (however small its scale)."""
    lin = np.asarray(m, np.float64)[:3, :3]
    if np.linalg.svd(lin, compute_uv=False)[-1] <= 0.0:
        return False
    try:
        return bool(np.isfinite(np.linalg.inv(lin)).all())
    except np.linalg.LinAlgError:
        return False


def _read_weights(obj):
    """(groups (V, K) vertex group indices, -1 for none; weights (V, K)) of a mesh object, as they are now."""
    me = obj.data
    rows = [[(g.group, g.weight) for g in v.groups] for v in me.vertices]
    k = max([len(r) for r in rows] + [1])
    groups = np.full((len(rows), k), -1, np.int64)
    weights = np.zeros((len(rows), k))
    for i, r in enumerate(rows):
        if r:
            groups[i, :len(r)], weights[i, :len(r)] = zip(*r)
    return groups, weights


class _Garment:
    """One garment: its mesh's points and edges, its vertex group weights, its protected vertices, and per sampled
    frame what was measured and the matrices its deformation uses."""

    def __init__(self, obj, protect: str):
        why = PB.write_refusal(obj)
        if why:
            raise Refused(f"{why}: Push Out can't write it")
        me = obj.data
        if me.shape_keys is not None:
            raise Refused(f"{obj.name} has shape keys: Push Out supports meshes without them (apply or remove them "
                          "first)")
        reads = _dependents(obj)
        if reads:
            raise Refused(f"{obj.name}'s vertices or object are read by {', '.join(reads[:3])}: what reads them "
                          "would change as Push Out moves them")
        self.texspace = _dependents(obj, True)        # what reads its texture space: refused where it is automatic
        paths = _animated_paths(me)
        if any(_moves_positions(me, p) for p in paths):
            raise Refused(f"{obj.name}'s vertex positions are animated or driven: Push Out would be overwritten")
        self.weights_animated = any(_WEIGHT_PATH.fullmatch(p) for p in paths)     # read again at each frame
        if protect and protect not in obj.vertex_groups:
            raise Refused(f"{obj.name} has no {protect} vertex group to protect")
        self.protect = obj.vertex_groups[protect].index if protect else -1
        self.obj = obj
        n = len(me.vertices)
        co = np.empty(n * 3, np.float64)
        me.vertices.foreach_get("co", co)
        self.co = co.reshape(-1, 3)
        edges = np.empty(len(me.edges) * 2, np.int64)
        me.edges.foreach_get("vertices", edges)
        self.edges = edges.reshape(-1, 2)
        self.groups, self.weights = _read_weights(obj)
        self.protected = np.zeros(n, bool)                 # from the sampled frames' weights (capture)
        self.frames: list[dict] = []
        self.bound = False

    @property
    def name(self) -> str:
        return self.obj.name

    def _protect(self, groups, weights) -> None:
        """Add the vertices with a weight above 0 in the Protect group (at some frame) to the protected ones."""
        if self.protect >= 0:
            self.protected |= ((groups == self.protect) & (weights > 0.0)).any(1)

    def check(self, arm, head_rigs, use_range: bool, at: str = "") -> None:
        """Refuse a garment that isn't bound to `arm` the way Push Out supports, or unbound over a range, or whose
        texture space a driver reads, if it is automatic at this frame."""
        obj = self.obj
        reads = self.texspace if obj.data.use_auto_texspace else []
        if reads:
            raise Refused(f"{obj.name}'s vertices or object are read by {', '.join(reads[:3])}{at}: what reads them "
                          "would change as Push Out moves them")
        mods = [m for m in obj.modifiers if m.show_viewport]
        if not mods:
            if use_range:
                raise Refused(f"{obj.name} has no Armature modifier on{at}: over a frame range Push Out needs a "
                              "garment bound to the rig (Bind to Body); turn Frame Range off to push it as it shows")
            self.bound = False
            return
        if len(mods) > 1 or mods[0].type != "ARMATURE":
            names = ", ".join(f"{m.name} ({m.type.replace('_', ' ').title()})" for m in mods)
            raise Refused(f"{obj.name} has {names} on in the viewport{at}: Push Out supports one Armature modifier "
                          "on the rig and no other (turn the others off in the viewport, or apply them)")
        m = mods[0]
        if m.object != arm:
            if m.object is not None and m.object in head_rigs:
                raise Refused(f"{obj.name} is bound to the head rig {m.object.name} (separate skeletons): Push Out "
                              f"supports garments bound to the body rig {arm.name} only")
            raise Refused(f"{obj.name}'s Armature modifier deforms it by "
                          f"{m.object.name if m.object else 'no object'}, not {arm.name}")
        why = [label for on, label in ((m.use_deform_preserve_volume, "Preserve Volume"),
                                       (m.use_bone_envelopes, "Bone Envelopes"),
                                       (not m.use_vertex_groups, "Vertex Groups off"),
                                       (m.use_multi_modifier, "Multi Modifier"),
                                       (bool(m.vertex_group), f"vertex group {m.vertex_group}")) if on]
        if why:
            raise Refused(f"{obj.name}'s Armature modifier uses {', '.join(why)}{at}: Push Out supports plain "
                          "linear skinning by vertex groups")
        self.bound = True

    def bones(self, arm_ev, at: str = "", groups=None, weights=None):
        """(index (G + 1,): each vertex group's index into mats, -1 for none; mats (N, 4, 4): the deforming bones'
        pose x inverse rest matrices in armature space; the largest coordinate of those bones' rest and pose
        matrices). Refuses a bone with B-Bone segments or Multiply Vertex Group by Envelope that weighs a vertex
        (by `groups` and `weights`, the garment's own by default)."""
        groups = self.groups if groups is None else groups
        weights = self.weights if weights is None else weights
        used = {int(g) for g in groups[(groups >= 0) & (weights > 0.0)]}
        vgs = self.obj.vertex_groups
        index = np.full(len(vgs) + 1, -1, np.int64)
        mats, odd, size = [], [], 0.0
        for gi in range(len(vgs)):
            name = vgs[gi].name
            pb, bone = arm_ev.pose.bones.get(name), arm_ev.data.bones.get(name)
            if pb is None or bone is None or not bone.use_deform:
                continue
            if gi in used and (bone.bbone_segments > 1 or bone.use_envelope_multiply):
                odd.append(name)
            index[gi] = len(mats)
            pose, rest = np.array(pb.matrix, np.float64), np.array(bone.matrix_local, np.float64)
            mats.append(pose @ np.linalg.inv(rest))
            size = max(size, float(np.abs(pose[:3, 3]).max()), float(np.abs(rest[:3, 3]).max()))
        if odd:
            raise Refused(f"{self.name} is deformed by bones with B-Bone segments or Multiply Vertex Group by "
                          f"Envelope{at} ({', '.join(odd[:5])}): Push Out supports plain linear skinning")
        return index, np.array(mats).reshape(-1, 4, 4), size

    @staticmethod
    def bone_groups(groups, index):
        """(N, K) vertex groups (N, K) as indices into a frame's bone matrices."""
        return np.where(groups >= 0, index[groups], -1)

    def capture(self, context, arm, surface, at: str = "") -> None:
        """Measure the garment as it shows now and keep what its deformation uses, checking that linear skinning
        (or its transform alone, unbound) puts its vertices where they show."""
        dg = context.evaluated_depsgraph_get()
        co, _, _ = PB.evaluated(context, self.obj)
        if len(co) != len(self.co):
            raise Refused(f"{self.name} shows {len(co)} vertices for {len(self.co)} in its mesh{at}")
        O = np.array(self.obj.evaluated_get(dg).matrix_world, np.float64)
        groups, weights = _read_weights(self.obj) if self.weights_animated else (self.groups, self.weights)
        self._protect(groups, weights)
        frame = {"co": co, "O": O, "A": None, "index": None, "mats": None, "groups": groups, "weights": weights}
        size = max(float(np.abs(co).max(initial=0.0)), float(np.abs(self.co).max(initial=0.0)),
                   float(np.abs(O[:3, 3]).max()))
        if self.bound:
            arm_ev = arm.evaluated_get(dg)
            A = np.array(arm_ev.matrix_world, np.float64)
            if not _invertible(A):
                raise Refused(f"{arm.name} has a scale of zero{at}")
            index, mats, pivots = self.bones(arm_ev, at, groups, weights)
            frame.update(A=A, index=index, mats=mats)
            scale = float(np.linalg.svd(A[:3, :3], compute_uv=False)[0])
            size = max(size, float(np.abs(A[:3, 3]).max()), pivots, pivots * scale)
        frame["size"] = size
        off = self.off(frame, self.co, co, surface.mm)
        if off > self.tol(frame, self.co, co, surface.mm):
            raise Refused(f"{self.name} doesn't show where its {'skinning' if self.bound else 'transform'} puts it"
                          f"{at} ({off:.3f} mm off): something else deforms it, which Push Out can't carry back")
        frame["signed"], frame["ambiguous"] = surface.signed(co)
        self.frames.append(frame)

    def off(self, frame, mesh_co, shown, mm: float) -> float:
        """How far in mm, at most, the points `shown` are from where a sampled frame's skinning (or transform,
        unbound) puts the mesh coordinates `mesh_co`."""
        O = frame["O"]
        if frame["A"] is None:
            predicted = mesh_co @ O[:3, :3].T + O[:3, 3]
        else:
            predicted = U.posed(U.blend(self.bone_groups(frame["groups"], frame["index"]), frame["weights"],
                                        frame["mats"]), frame["A"], O, mesh_co)
        return float(np.linalg.norm(predicted - shown, axis=1).max(initial=0.0)) * mm

    @staticmethod
    def tol(frame, mesh_co, shown, mm: float) -> float:
        """The model check's tolerance in mm: MODEL_MM, or MODEL_ULPS float32 steps of the largest coordinate or
        offset involved."""
        size = max(frame["size"], float(np.abs(mesh_co).max(initial=0.0)), float(np.abs(shown).max(initial=0.0)))
        return max(MODEL_MM, MODEL_ULPS * float(np.finfo(np.float32).eps) * size * mm)

    def jacobians(self, fi: int, idx) -> np.ndarray:
        """(N, 3, 3): how a mesh move of vertices `idx` shows in world space at sampled frame `fi`."""
        f = self.frames[fi]
        if f["A"] is None:
            return np.repeat(f["O"][None, :3, :3], len(idx), axis=0)
        return U.jacobians(U.blend(self.bone_groups(f["groups"][idx], f["index"]), f["weights"][idx], f["mats"]),
                           f["A"], f["O"])


class _Saved:
    """What Push Out gives back if it fails: the garments' vertex positions, the report on the armature, the
    report's colour layers on the garments."""

    def __init__(self, arm, garments):
        self.arm = arm
        self.report = PB._plain(arm[PB.PROP_REPORT]) if PB.PROP_REPORT in arm else None
        self.co = [(g.obj, g.co.copy()) for g in garments]
        self.colours = []
        for g in garments:
            attr = P.owned_colours(g.obj.data)
            if attr is not None:
                data = np.empty(len(attr.data) * 4, np.float32)
                attr.data.foreach_get("color", data)
                self.colours.append((g.obj, attr.name, data))

    def restore(self) -> None:
        for obj, co in self.co:
            obj.data.vertices.foreach_set("co", co.astype(np.float32).ravel())
            obj.data.update()
        for obj, name, data in self.colours:
            attr = obj.data.color_attributes.get(name)
            if attr is not None and len(attr.data) * 4 == len(data):
                attr.data.foreach_set("color", data)
                obj.data.update()
        if self.report is None:
            self.arm.pop(PB.PROP_REPORT, None)
        else:
            self.arm[PB.PROP_REPORT] = self.report
        self.arm.update_tag()                                    # what reads the report follows it back


def _refresh(obj, signed, ambiguous) -> bool:
    """Refresh the report's colour layer on a garment, if it carries one, in place; other layers are left alone."""
    attr = P.owned_colours(obj.data)
    if attr is None or len(attr.data) != len(signed):
        return False
    attr.data.foreach_set("color", P.ramp(signed, ambiguous, RED_MM).ravel())
    obj.data.update()
    return True


def _surface(context, kept, frames, fi, cache):
    """The skin at sampled frame `fi` (the frame set first, over a range); as it shows now without a range."""
    if frames is None:
        if "now" not in cache:
            cache["now"] = PB.SkinSurface(context, kept.skins)
        return cache["now"]
    context.scene.frame_set(frames[fi])
    kept.enable_skin(context)
    return PB.SkinSurface(context, kept.skins, frames[fi])


# What of a mesh Push Out's write may change (its vertex positions, the report's colours): the elements whose
# positions or normals follow the vertices, the layers holding positions and colours, shape keys, the texture space
# (automatic, it follows the bounds). Of an object: its mesh's (`data.`), its bound box and dimensions. Edges, UV maps
# and byte corner colours don't change.
_GEOMETRY = ("vertices", "polygons", "loops", "loop_triangles", "vertex_normals", "polygon_normals", "corner_normals",
             "attributes", "color_attributes", "shape_keys", "texspace_location", "texspace_size")
_WHOLE = ("bound_box", "dimensions", "shape_keys", "texspace_location", "texspace_size")     # read whatever follows
_GEOMETRY_RE = "|".join(_GEOMETRY)
# A segment of a data path that may read geometry
_SEGMENT = re.compile(rf'(?:^|\.)(?P<seg>data\.(?:{_GEOMETRY_RE})|{_GEOMETRY_RE}|bound_box|dimensions)\b')
# The properties of those elements that follow the vertex positions, or hold the colours
_GEOMETRY_PROP = re.compile(r'\.(?:co|undeformed_co|normal|center|area|tangent|bitangent|bitangent_sign|split_normals'
                            r'|vector|color|color_srgb)\b')
# The next step of a data path: a key (quoted, with Blender's escapes), an index, or a property
_ACCESSOR = re.compile(r'\[(?:"(?:[^"\\]|\\.)*"|\d+)\]|\.\w+')
_UNRESOLVED = (ValueError, TypeError, AttributeError, KeyError, IndexError)
_ORIGINAL = re.compile(r'(?:^|\.)original(?:\.|\[|$)')         # a step to a datablock's original, in a data path
_QUOTED = re.compile(r'\["(?:[^"\\]|\\.)*"\]')                  # ... outside its quoted keys (a name can hold anything)


def _reads_segment(root, path, m, obj, auto: bool, whole: bool = False) -> bool:
    """Whether the geometry segment `m` of a driver target's data path, from `root`, reads something of `obj` that Push
    Out's write changes: what comes before it must resolve to the garment (or its mesh); then a bound box, dimensions or
    shape keys always do, the texture space if `auto` (it follows the bounds), a layer only if it is the
    positions or the report's colours, and an element if the property read follows the positions (or the path stops at
    the element itself). With `whole` (an object that follows a garment: what it shows is made anew), anything read
    through the object does (its bound box and dimensions, which its original has too; `data.`: the mesh it shows,
    its texture space if automatic), and nothing read from its mesh datablock itself, or from its original's, which
    nothing changes."""
    seg = m["seg"]
    name = seg.rsplit(".", 1)[-1]
    prefix = path[:m.start()]
    try:
        owner = root.path_resolve(prefix) if prefix else root
    except _UNRESOLVED:
        return False                                             # it names nothing there now: it reads nothing
    if owner is None or getattr(owner, "original", owner) != (obj.data if seg in _GEOMETRY else obj):
        return False
    if whole:                                                    # what it shows only, not what it is made from
        shown = name in ("bound_box", "dimensions") or (seg not in _GEOMETRY
                                                        and not _ORIGINAL.search(_QUOTED.sub("[]", prefix)))
        return shown and (name not in ("texspace_location", "texspace_size")
                          or getattr(obj.data, "use_auto_texspace", True))
    if name in ("texspace_location", "texspace_size"):          # follows the bounds only if automatic
        return auto
    if name in _WHOLE:
        return True
    rest = path[m.end():]
    if name in ("attributes", "color_attributes"):
        acc = _ACCESSOR.match(rest)
        if acc is None:
            return True                                          # the layers themselves
        try:
            attr = root.path_resolve(path[:m.end() + acc.end()])
        except _UNRESOLVED:
            return False                                         # a layer that isn't there
        owned = P.owned_colours(obj.data)
        if not isinstance(attr, bpy.types.Attribute) or (attr.name != "position"
                                                         and (owned is None or attr.name != owned.name)):
            return False                                         # a setting of the layers, or a layer left alone
        rest = rest[acc.end():]
    return bool(_GEOMETRY_PROP.search(rest)) or not re.search(r'\.\w', rest)


def _root(var, target):
    """The ID a driver variable's target reads from: its own, or for a context variable the active scene or view
    layer (whatever ID the target still holds from before it was one)."""
    if var.type == "CONTEXT_PROP":
        return {"ACTIVE_SCENE": bpy.context.scene,
                "ACTIVE_VIEW_LAYER": bpy.context.view_layer}.get(getattr(target, "context_property", None))
    return target.id


def _reads_geometry(obj, var, auto: bool = False, whole: bool = False) -> bool:
    """Whether a driver variable reads something of `obj` that Push Out's write may change (`_reads_segment`),
    directly or through another ID or the active scene or view layer, its texture space only if `auto`.
    Transforms, a mesh's settings, custom properties, weights or other layers aren't."""
    for t in var.targets:
        root = _root(var, t)
        if root is None:
            continue
        if not whole and root == obj.data and var.type != "SINGLE_PROP":
            return True
        if any(_reads_segment(root, t.data_path, m, obj, auto, whole) for m in _SEGMENT.finditer(t.data_path)):
            return True
    return False


def _drivers():
    """(the ID holding it, its F-curve) of every driver in the file, those of embedded node trees (a material's, a
    world's...) included: every kind of datablock in `bpy.data` is looked through, each driver given once."""
    kinds = [p.identifier for p in bpy.data.bl_rna.properties if p.type == "COLLECTION"]
    seen = set()
    for kind in kinds:
        for idb in getattr(bpy.data, kind, ()):
            if not isinstance(idb, bpy.types.ID):
                continue
            for owner in (idb, getattr(idb, "node_tree", None)):
                ad = getattr(owner, "animation_data", None) if owner is not None else None
                for fc in ad.drivers if ad is not None else ():
                    if fc.as_pointer() not in seen:
                        seen.add(fc.as_pointer())
                        yield idb, fc


def _drivers_reading(obj, auto: bool = False):
    """(the ID holding the driver, its data path) of every driver on in the file that reads the garment's geometry
    (its texture space too if `auto`)."""
    for idb, fc in _drivers():
        if not fc.mute and any(_reads_geometry(obj, v, auto) for v in fc.driver.variables):
            yield idb, fc.data_path


def _dependents(obj, texspace: bool = False) -> list[str]:
    """The drivers anywhere that read a garment's geometry, which may change as Push Out moves its vertices; with
    `texspace`, those that read only its texture space, which follows the vertices where it is automatic (checked at
    each sampled frame). They are refused up front: Blender doesn't always evaluate a driver again when the mesh it
    reads is written, so measuring again can't vouch for what it drives."""
    plain = list(dict.fromkeys(f"a driver on {idb.name} ({path})" for idb, path in _drivers_reading(obj)))
    if not texspace:
        return plain
    return [d for d in dict.fromkeys(f"a driver on {idb.name} ({path})" for idb, path in _drivers_reading(obj, True))
            if d not in plain]


def _reached(context, tag, every: bool = False) -> list:
    """What Blender evaluates again (originals) once `tag()` has tagged datablocks as a write tags them, by whatever
    it links to them (a modifier, a constraint, a parent, nodes, a driver it links), on at this frame or not: the next
    update says what it reached. A datablock reached for its shading only is left out, unless `every`."""
    for _ in range(2):                                           # what is pending already isn't theirs
        context.view_layer.update()
    reached = []

    def collect(scene, depsgraph):
        if not reached and depsgraph.scene == context.scene and depsgraph.view_layer == context.view_layer:
            reached.append([u.id.original for u in depsgraph.updates if every
                            or u.is_updated_geometry or u.is_updated_transform or not u.is_updated_shading])

    bpy.app.handlers.depsgraph_update_post.append(collect)
    try:
        tag()
        context.view_layer.update()
    finally:
        bpy.app.handlers.depsgraph_update_post.remove(collect)
    return reached[0] if reached else []


def _followers(context, objs) -> list:
    """What follows the vertices of `objs` (the garments): what Blender evaluates again when their meshes are written
    (`_reached`), they and their meshes left out."""
    reached = _reached(context, lambda: [o.data.update() for o in objs])
    if any(o not in reached for o in objs):
        raise Refused(f"Blender doesn't say what follows the vertices of {', '.join(o.name for o in objs)} (it "
                      "didn't evaluate them again when asked): Push Out can't tell whether the skin or the rig does")
    own = set(objs) | {o.data for o in objs}
    return [i for i in reached if i not in own]


_REPORT_KEY = re.compile(r'\["' + re.escape(PB.PROP_REPORT) + r'"\]')


def _report_readers(arm) -> list:
    """(the ID holding it, its F-curve) of the drivers on that read the report on `arm`: a variable does, directly or
    through another ID or the active scene or view layer (any place in its path where the report's key follows what
    resolves to the armature), or the expression, if the driver is scripted, names the report's key (whose report,
    it doesn't say: it counts)."""
    def reads(var, t) -> bool:
        root = _root(var, t)
        for m in _REPORT_KEY.finditer(t.data_path) if root is not None else ():
            prefix = t.data_path[:m.start()]
            try:
                owner = root.path_resolve(prefix) if prefix else root
            except _UNRESOLVED:
                continue
            if getattr(owner, "original", owner) == arm:
                return True
        return False

    return [(idb, fc) for idb, fc in _drivers() if not fc.mute
            and (fc.driver.type == "SCRIPTED" and PB.PROP_REPORT in fc.driver.expression
                 or any(reads(var, t) for var in fc.driver.variables for t in var.targets))]


def _touch(fc) -> bool:
    """Write the value a driver drives back as it is, as an edit of it does: Blender then tags what that property
    reaches, and no more. Only for an object's own property (its location, its colour, its visibility...), where an
    edit and a driver reach the same things, and only a plain value or one element of a plain array; False for any
    other (a matrix, a modifier's, a bone's or a datablock's property, a custom property): nothing is written then."""
    obj, name = fc.id_data, fc.data_path
    prop = obj.bl_rna.properties.get(name) if isinstance(obj, bpy.types.Object) and name.isidentifier() else None
    if prop is None or prop.is_readonly or prop.type not in {"BOOLEAN", "INT", "FLOAT", "ENUM"}:
        return False
    try:
        if not getattr(prop, "is_array", False):
            setattr(obj, name, getattr(obj, name))
        elif prop.array_dimensions[1] or not 0 <= fc.array_index < prop.array_length:
            return False                                         # a matrix: its rows aren't what a tuple of it gives
        else:
            values = getattr(obj, name)
            values[fc.array_index] = values[fc.array_index]
        return True
    except _UNRESOLVED + (RuntimeError,):
        return False


def _report_reach(context, holder, fc) -> list:
    """What follows a driver that reads the report (`_reached`): what its driven property reaches where Blender says
    (`_touch`, the write seen to reach its holder), with the object holding it (its own visibility comes back as
    shading only) unless what is driven is its viewport colour, or else all of what holds it."""
    if _touch(fc):
        reached = _reached(context, lambda: _touch(fc), every=True)
        if fc.id_data in reached:
            return _reached(context, lambda: _touch(fc)) + ([] if fc.data_path == "color" else [fc.id_data])
    return _reached(context, holder.update_tag)


def _tied(objs, reached) -> list[str]:
    return [o.name for o in objs if o in reached or o.data in reached]


def _check_followers(context, garments, skins, rigs, at: str = "") -> None:
    """Refuse garments whose vertices the skin or a rig follows (`_followers`: at this frame or another, the measurement
    wouldn't hold, or the rig wouldn't stay as it is), or that are followed by an object whose geometry a driver reads
    (Blender doesn't always evaluate such a driver again: `_dependents`). Other followers follow the push. Then what
    follows the report (`_check_report`)."""
    names = ", ".join(g.name for g in garments)
    reached = _followers(context, [g.obj for g in garments])
    tied = _tied(skins + rigs, reached)
    if tied:
        raise Refused(f"{', '.join(tied)} follow{'s' if len(tied) == 1 else ''} the vertices of {names}{at} (a "
                      "constraint, a driver, a modifier or a parent links to them): Push Out's measurement wouldn't "
                      "hold as it moves them")
    objs = [i for i in reached if isinstance(i, bpy.types.Object)]
    reads = list(dict.fromkeys(f"a driver on {idb.name} ({fc.data_path})" for idb, fc in _drivers() if not fc.mute
                               and any(_reads_geometry(o, v, True, True) for v in fc.driver.variables for o in objs)))
    if reads:
        raise Refused(f"{', '.join(reads[:3])} reads the shape of an object that follows the vertices of {names}{at}: "
                      "what it drives would change as Push Out moves them")
    _check_report(context, garments, skins, rigs, at)


def _check_report(context, garments, skins, rigs, at: str = "") -> None:
    """Refuse when the skin, a rig or a garment follows the report Push Out rewrites on the rig (`rigs[0]`): what
    Blender evaluates again when the property a driver reading the report drives (`_report_readers`) is written, or
    all of what holds it (`_report_reach`), at this frame or another. What else reads the report (a material, a
    light, an object's colour nothing measured follows) follows it."""
    readers = _report_readers(rigs[0])
    measured = skins + rigs + [g.obj for g in garments]
    tied, reads = [], []
    for holder, fc in readers:
        names = _tied(measured, _report_reach(context, holder, fc))
        if names:
            tied += [n for n in names if n not in tied]
            reads.append(f"a driver on {holder.name} ({fc.data_path})")
    if tied:
        raise Refused(f"{', '.join(tied)} follow{'s' if len(tied) == 1 else ''} the Penetration Report on "
                      f"{rigs[0].name}{at}, which Push Out writes again ({', '.join(reads[:3])} "
                      f"read{'s' if len(reads) == 1 else ''} it): its measurement wouldn't hold")


def _visibility(objs) -> tuple:
    """Whether each object is hidden: in viewports, in renders, in the view layer shown."""
    return tuple((o.hide_viewport, o.hide_render, o.hide_get()) for o in objs)


def _skin_print(context, skins) -> bytes:
    """An exact fingerprint of meshes (the skin's, or a garment) as they show now: their transform (a flat mesh can
    keep its points under a scale that changes it), their points and their triangles, wound outward, with each one's
    polygon."""
    h = hashlib.blake2b(digest_size=32)
    dg = context.evaluated_depsgraph_get()
    for o in skins:
        h.update(np.array(o.evaluated_get(dg).matrix_world, np.float64).tobytes())
        co, tris, polys = PB.evaluated(context, o)
        h.update(np.int64(len(co)).tobytes())
        h.update(np.ascontiguousarray(co, np.float64).tobytes())
        h.update(np.int64(len(tris)).tobytes())
        h.update(np.ascontiguousarray(tris, np.int64).tobytes())
        h.update(np.ascontiguousarray(polys, np.int64).tobytes())
    return h.digest()


def _garment_print(context, obj) -> bytes:
    """An exact fingerprint of a garment as it shows now: its transform, points, triangles and polygons."""
    return _skin_print(context, [obj])


def _pose_print(context, rigs) -> bytes:
    """An exact fingerprint of the rigs as they show now: their transform and every bone's pose matrix."""
    h = hashlib.blake2b(digest_size=32)
    dg = context.evaluated_depsgraph_get()
    for r in rigs:
        ev = r.evaluated_get(dg)
        h.update(np.array(ev.matrix_world, np.float64).tobytes())
        for pb in ev.pose.bones:
            h.update(np.array(pb.matrix, np.float64).tobytes())
    return h.digest()


def _link(context, obj) -> None:
    context.scene.collection.objects.link(obj)


class _Trial:
    """A copy of a garment (object and mesh, its modifiers, transform, parent and animation) that Blender evaluates
    as it does the garment, for trying coordinates without touching the garment. Removed on exit, and if making it
    fails half way."""

    def __init__(self, context, obj):
        self.context, self.obj = context, obj
        self.me = self.tmp = None

    def __enter__(self):
        try:
            self.me = self.obj.data.copy()
            self.tmp = self.obj.copy()
            self.tmp.data = self.me
            self.tmp.name = "mfb_push_out_trial"
            self.tmp.hide_viewport = False
            _link(self.context, self.tmp)
        except BaseException:
            self.__exit__()
            raise
        return self

    def show(self, co):
        """The copy's evaluated world points at mesh coordinates co."""
        self.me.vertices.foreach_set("co", np.asarray(co).astype(np.float32).ravel())
        self.me.update()
        return PB.evaluated(self.context, self.tmp)[0]

    def __exit__(self, *exc):
        if self.tmp is not None:
            bpy.data.objects.remove(self.tmp)
            self.tmp = None
        if self.me is not None:
            bpy.data.meshes.remove(self.me)
            self.me = None
        return False


def _shows_as_written(context, arm, head_rigs, g, frame, use_range: bool, at: str, mm: float, written, shown=None):
    """Refuse (raise) unless garment `g`, written at mesh coordinates `written`, shows as sampled `frame` said it
    would: the same modifier rules and binding, the same bone rules for that frame's weights, the same number of
    vertices, where that frame's skinning (or transform) puts them. Returns the points it shows."""
    was_bound = frame["A"] is not None
    if g.weights_animated:
        groups, weights = _read_weights(g.obj)
        if groups.shape != frame["groups"].shape or not (np.array_equal(groups, frame["groups"])
                                                         and np.array_equal(weights, frame["weights"])):
            raise Refused(f"{g.name}'s vertex group weights changed as Push Out moved it{at}: something that depends "
                          "on its vertices changes them, which Push Out can't carry back")
    g.check(arm, head_rigs, use_range, at)
    if g.bound != was_bound:
        raise Refused(f"{g.name}'s Armature modifier switched {'on' if g.bound else 'off'} as Push Out moved it{at}: "
                      "something that depends on its vertices changes it, which Push Out can't carry back")
    if was_bound:
        g.bones(arm.evaluated_get(context.evaluated_depsgraph_get()), at, frame["groups"], frame["weights"])
    if shown is None:
        shown = PB.evaluated(context, g.obj)[0]
    if len(shown) != len(written):
        raise Refused(f"{g.name} shows {len(shown)} vertices for {len(written)} in its mesh{at} once moved: something "
                      "that depends on its vertices changes it, which Push Out can't carry back")
    off = g.off(frame, written, shown, mm)
    if off > g.tol(frame, written, shown, mm):
        raise Refused(f"{g.name} doesn't show where Push Out put it{at} ({off:.3f} mm off): something that depends "
                      "on its vertices moves it, which Push Out can't carry back")
    return shown


def push_out(context, kept, arm, garments, frames, gap_mm: float, rings: int, write_report) -> dict:
    """Measure, move, write and measure again. Every garment carries a `trial` (a `_Trial` copy): candidates and the
    falloff are tried and measured on the copies, and the garments are written once, when every move is known. Then
    `write_report(tally)` writes the report, and every sampled frame is shown again: what reads the report (a driver,
    whatever its route) must leave the skin, the rigs and the garments as measured. The caller gives the frame back
    (`kept`), the garments and the report if this raises. Returns what the report says."""
    head_rigs = PB._head_rigs(context, arm)[1:]
    n_frames = len(frames) if frames else 1
    use_range = frames is not None
    rigs = [arm] + head_rigs
    cache = {}
    for fi in range(n_frames):                                   # 1. measure, checking each frame
        at = f" at frame {frames[fi]}" if frames else ""
        surface = _surface(context, kept, frames, fi, cache)
        _check_followers(context, garments, kept.skins, rigs, at)
        cache[("skin", fi)] = _skin_print(context, kept.skins)
        cache[("pose", fi)] = _pose_print(context, rigs)
        for g in garments:
            g.check(arm, head_rigs, use_range, at)
            g.capture(context, arm, surface, at)
    mm = PB.mm_per_unit(context)
    for g in garments:                                           # 2. seeds, each at its deepest frame
        signed = np.stack([f["signed"] for f in g.frames])
        amb = np.stack([f["ambiguous"] for f in g.frames])
        g.seed, g.seed_frame, g.frozen, g.under_before = U.seeds(signed, amb, g.protected)
        g.seed_ids = np.flatnonzero(g.seed)
        g.seed_start = signed[g.seed_frame[g.seed_ids], g.seed_ids]     # each seed's clearance at its frame
        g.seed_moves = np.zeros((len(g.seed_ids), 3))
    with contextlib.ExitStack() as copies:                       # 3.-5. tried on copies, gone before the write
        for g in garments:
            g.trial = copies.enter_context(_Trial(context, g.obj))
        _check_copies(context, kept, garments, rigs, frames, cache)
        _try_out(context, kept, arm, head_rigs, garments, frames, gap_mm, rings, cache, mm)
    tally, at_worst, found = _measure(context, kept, arm, head_rigs, garments, frames, cache, mm, on_copies=False)
    same = all(np.array_equal(at_worst[g.name][0], g.colours[0]) and np.array_equal(at_worst[g.name][1], g.colours[1])
               for g in garments)
    if not same or any(len(w) or b.any() for w, b in found):    # 6. written once, 7. measured
        raise Refused("the garments don't show as their copies did once written: something tied to them moves them")
    write_report(tally)                                          # 8. the report written, every frame shown again
    _recheck(context, kept, arm, head_rigs, garments, frames, cache, mm)
    for g in garments:                                           # what became of each seed, as measured
        g.status = U.status_of(g.after, gap_mm, g.moved[g.seed_ids])
    return {"tally": tally, "at_worst": at_worst, "largest_mm": max(g.largest for g in garments)}


def _recheck(context, kept, arm, head_rigs, garments, frames, cache, mm) -> None:
    """Refuse unless, at every sampled frame, the skin, the rigs and each garment (its points and faces) show exactly
    as measured once the report is written."""
    rigs = [arm] + head_rigs
    for fi in range(len(frames) if frames else 1):
        at = f" at frame {frames[fi]}" if frames else ""
        _goto(context, kept, frames, fi)
        context.view_layer.update()
        for g in garments:                    # as each measurement checks it: modifiers, binding, weights, bones
            _shows_as_written(context, arm, head_rigs, g, g.frames[fi], frames is not None, at, mm, g.co + g.moves)
        moved = [g.name for g in garments if _garment_print(context, g.obj) != g.final[fi]]
        if (_skin_print(context, kept.skins), _pose_print(context, rigs)) != (cache[("skin", fi)],
                                                                            cache[("pose", fi)]) or moved:
            raise Refused(f"the skin, the rig or {', '.join(g.name for g in garments)} changes{at} once the "
                          "Penetration Report is written: something reads the report, and Push Out's measurement "
                          "wouldn't hold")


def _shown(context, skins, rigs, garments) -> tuple:
    """The skin, the rigs and the garments as they show now (prints)."""
    return (_skin_print(context, skins), _pose_print(context, rigs),
            [_garment_print(context, g.obj) for g in garments])


def _goto(context, kept, frames, fi) -> None:
    if frames is not None:
        context.scene.frame_set(frames[fi])
        kept.enable_skin(context)


_STACK_FLAGS = ("show_viewport", "use_deform_preserve_volume", "use_bone_envelopes", "use_vertex_groups",
                "use_multi_modifier", "vertex_group", "object", "invert_vertex_group")


def _stack(obj, dg) -> list:
    """A garment's modifiers on in the viewport as evaluated now (drivers and animation applied): each one's name,
    type and the settings that change how it deforms, pointers by name."""
    def value(m, f):
        v = getattr(m, f, None)
        return getattr(v, "original", v).name if isinstance(v, bpy.types.ID) else v
    return [(m.name, m.type) + tuple(value(m, f) for f in _STACK_FLAGS) for m in obj.evaluated_get(dg).modifiers
            if m.show_viewport]


def _check_copies(context, kept, garments, rigs, frames, cache) -> None:
    """Refuse unless, at every sampled frame, each copy shows exactly where and how its garment does (points,
    transform, modifiers on and their settings, animated weights), and the skin and the rigs show as they did
    without the copies."""
    for fi in range(len(frames) if frames else 1):
        at = f" at frame {frames[fi]}" if frames else ""
        _goto(context, kept, frames, fi)
        same = (_skin_print(context, kept.skins), _pose_print(context, rigs)) == (cache[("skin", fi)],
                                                                                cache[("pose", fi)])
        if not same:
            raise Refused(f"the skin or the rig changes{at} when a copy of the garments is added: something on it "
                          "depends on the scene's objects, which Push Out can't measure")
        dg = context.evaluated_depsgraph_get()
        for g in garments:
            shown = g.trial.show(g.co)
            weights = (not g.weights_animated
                       or all(np.array_equal(a, b) for a, b in zip(_read_weights(g.trial.tmp),
                                                                   (g.frames[fi]["groups"], g.frames[fi]["weights"]))))
            same = (weights and np.array_equal(shown, g.frames[fi]["co"])
                    and _stack(g.trial.tmp, dg) == _stack(g.obj, dg)
                    and np.array_equal(np.array(g.trial.tmp.evaluated_get(dg).matrix_world),
                                       np.array(g.obj.evaluated_get(dg).matrix_world)))
            if not same:
                raise Refused(f"a copy of {g.name} doesn't show where it does{at}: something tied to the object "
                              "itself (its name, a driver reading it) moves it, which Push Out can't try out")


def _try_out(context, kept, arm, head_rigs, garments, frames, gap_mm, rings, cache, mm) -> None:
    """3. move each seed at its frame (its candidates measured on the copies), 4. to the mesh, 5. the falloff,
    measured on the copies until nothing is worse: sets each garment's `moves`."""
    use_range = frames is not None
    needed = sorted({int(f) for g in garments for f in g.seed_frame[g.seed_ids]})
    for fi in needed:
        surface = _surface(context, kept, frames, fi, cache)
        at_frame = f" at frame {frames[fi]}" if frames else ""
        query = lambda pts, s=surface: s.signed(pts, normals=True)     # noqa: E731
        for g in garments:
            at = np.flatnonzero(g.seed_frame[g.seed_ids] == fi)
            if not len(at):
                continue
            ids = g.seed_ids[at]
            start = g.frames[fi]["co"][ids]
            cand, _, valid = U.trail(start, query, gap_mm, mm)
            D, ok = U.carry(start, cand, valid, g.jacobians(fi, ids), g.frames[fi]["O"], g.co[ids])
            clear = np.full(ok.shape, -np.inf)
            for k in range(1, U.STEPS + 1):                      # each step's candidates, as Blender shows them
                if not ok[:, k].any():
                    continue
                co = g.co.copy()
                co[ids] += D[:, k]
                shown = _shows_as_written(context, arm, head_rigs, g, g.frames[fi], use_range, at_frame, mm, co,
                                          g.trial.show(co))
                c, a = surface.signed(shown[ids])
                clear[:, k] = np.where(ok[:, k] & ~np.asarray(a, bool), c, -np.inf)
            g.seed_moves[at], _ = U.pick(D, ok, clear, g.seed_start[at])  # the clearest, if clearer than its start
    for g in garments:
        g.pinned = np.zeros(len(g.co), bool)                     # neighbours measured newly under: they stay put
        g.pin_source = np.full(len(g.co), -1, np.int64)          # ... while the seed whose move did it is kept
    while True:                                                  # 5. falloff, measured on the copies
        for g in garments:
            moves, g.source = U.falloff(U.adjacency(g.edges, len(g.co)), g.seed_ids, g.seed_moves, rings,
                                        g.protected | g.frozen | g.pinned)
            g.moves = U.storable(g.co, moves)
            g.moves[g.seed_ids] = g.seed_moves
        _, at_worst, found = _measure(context, kept, arm, head_rigs, garments, frames, cache, mm, on_copies=True)
        if not any(len(w) or b.any() for w, b in found):
            for g in garments:                                   # the report's colours, as the copies measured
                g.colours = at_worst[g.trial.tmp.name]
            return
        for g, (worse, bad) in zip(garments, found):             # drop them, spread the falloff again, try again
            g.seed_moves[worse] = 0.0                            # (only moved ones count: each pass drops a seed
            pin = bad & ~np.isin(g.source, worse)                # or pins a neighbour, so it ends; a neighbour
            g.pinned |= pin                                      # whose seed is dropped, now or later, is tried
            g.pin_source[pin] = g.source[pin]                    # again with the next seed's move)
            free = g.pinned & np.isin(g.pin_source, worse)
            g.pinned[free], g.pin_source[free] = False, -1


def _measure(context, kept, arm, head_rigs, garments, frames, cache, mm, on_copies: bool):
    """Write the moves (to the copies, or once to the garments) and measure them as Blender shows them, checking at
    each sampled frame that the skin and the rigs show exactly as sampled and each garment as written. Returns
    (tally, at_worst, per garment (the moved seeds no better than at their start, the moved neighbours newly
    under))."""
    rigs = [arm] + head_rigs
    use_range = frames is not None
    checked = set()
    for g in garments:
        g.moved = g.moves.any(1)
        g.after = np.full(len(g.seed_ids), -np.inf)
        g.largest = 0.0
        g.final = {}
        me = g.trial.me if on_copies else g.obj.data
        me.vertices.foreach_set("co", (g.co + g.moves).astype(np.float32).ravel())
        me.update()
        if not on_copies:                                        # the colours too, so the checks see them
            _refresh(g.obj, *g.colours)
    objs = [g.trial.tmp if on_copies else g.obj for g in garments]
    by_obj = dict(zip(objs, garments))

    def seen(obj, fi, co, signed, amb):
        g = by_obj[obj]
        at = f" at frame {frames[fi]}" if frames else ""          # the edit may switch a modifier on, or a bone
        if fi not in checked:                                    # the skin and the rigs exactly as sampled
            checked.add(fi)
            if (_skin_print(context, kept.skins) != cache[("skin", fi)]
                    or _pose_print(context, rigs) != cache[("pose", fi)]):
                raise Refused(f"the skin or the rig changes as Push Out moves "
                              f"{', '.join(x.name for x in garments)}{at}: something on it depends on the garments, "
                              "which Push Out can't measure")
        _shows_as_written(context, arm, head_rigs, g, g.frames[fi], use_range, at, mm, g.co + g.moves, co)
        if not on_copies:                                        # its points and faces, as measured
            g.final[fi] = _garment_print(context, g.obj)
        if g.moved.any():
            g.largest = max(g.largest, float(np.linalg.norm(co[g.moved] - g.frames[fi]["co"][g.moved],
                                                            axis=1).max()) * mm)
        here = g.seed_frame[g.seed_ids] == fi                    # each seed at its own frame, measured again
        g.after[here] = np.where(amb[g.seed_ids[here]], -np.inf, signed[g.seed_ids[here]])

    tally, at_worst, _ = PB.measure(context, kept, kept.skins, objs, frames, True, seen)
    found = [(np.flatnonzero(g.moved[g.seed_ids] & ~(g.after > g.seed_start)),
              U.put_back(g.moved, g.seed, g.under_before, tally.meshes[o.name]["under"]))
             for g, o in zip(garments, objs)]
    return tally, at_worst, found


# ---------------------------------------------------------------- the operator

class MFB_OT_push_out(bpy.types.Operator):
    """Move the selected garments' vertices that go under the character's skin back above it, by a gap, their
    neighbours along with them, at the current frame or each at its deepest frame of a range"""
    bl_idname = "mfb.push_out"
    bl_label = "Push Out"
    bl_options = {"REGISTER", "UNDO"}

    armature: StringProperty(name="Rig", description="The character's armature (it must hold an assembled body). "
                             "Choosing it sets the frame range to its action's", options={"SKIP_SAVE"},
                             update=PB._rig_changed)
    use_range: BoolProperty(name="Frame Range", default=False,
                            description="Push each vertex out at its deepest frame of a range (the rig's action's, "
                                        "by default) instead of at the current frame only")
    frame_start: IntProperty(name="Start", default=1)
    frame_end: IntProperty(name="End", default=1)
    frame_step: IntProperty(name="Step", default=1, min=1)
    gap_mm: FloatProperty(name="Gap (mm)", default=1.0, min=0.1, max=20.0, soft_max=5.0,
                          description="How far above the skin a pushed vertex goes")
    falloff: IntProperty(name="Falloff (Rings)", default=3, min=0, max=50, soft_max=10,
                         description="How many rings of neighbours, along the garment's edges, share the move "
                                     "(0: only the vertices under the skin move)")
    protect: StringProperty(name="Protect", default="",
                            description="A vertex group whose vertices (weight above 0) never move. Blank: none")

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT"

    def invoke(self, context, event):
        arm = PB.rig_for(context, self.armature, PB._selected_meshes(context))
        self.armature = arm.name if arm else ""
        self.frame_start, self.frame_end = PB.default_range(context, arm)
        return context.window_manager.invoke_props_dialog(self, width=360)

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.prop_search(self, "armature", context.scene, "objects")
        layout.prop(self, "use_range")
        col = layout.column(align=True)
        col.active = self.use_range
        col.prop(self, "frame_start")
        col.prop(self, "frame_end")
        col.prop(self, "frame_step")
        layout.prop(self, "gap_mm")
        layout.prop(self, "falloff")
        obj = context.active_object
        if obj is not None and obj.type == "MESH":
            layout.prop_search(self, "protect", obj, "vertex_groups")
        else:
            layout.prop(self, "protect")

    def execute(self, context):
        selected = [o for o in PB._selected_meshes(context) if len(o.data.vertices)]
        if not selected:
            self.report({"ERROR"}, "Select the garments to push out")
            return {"CANCELLED"}
        arm = PB.rig_for(context, self.armature, selected)
        if arm is None:
            self.report({"ERROR"}, f"{self.armature} is not a rig with an assembled body in this scene"
                        if self.armature else "Pick the character's rig: make it the active object, or set Rig")
            return {"CANCELLED"}
        if self.use_range and self.frame_end < self.frame_start:
            self.report({"ERROR"}, f"End frame {self.frame_end} is before Start frame {self.frame_start}")
            return {"CANCELLED"}
        try:
            skins = PB.skin_meshes(context, arm)
        except PB.Refused as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        objs = [o for o in selected if o not in skins and not bind._is_character_mesh(o)]
        notes = [f"{o.name} is the character's skin, not a garment" if o in skins
                 else f"{o.name} is a mesh of a character, left alone" for o in selected if o not in objs]
        if not objs:
            self.report({"ERROR"}, "Select the garments to push out: " + "; ".join(notes))
            return {"CANCELLED"}
        out = [o.name for o in skins + objs if context.view_layer.objects.get(o.name) != o]
        if out:
            self.report({"ERROR"}, f"{', '.join(out)} isn't in the view layer: include its collection (its "
                                   "checkbox in the Outliner)")
            return {"CANCELLED"}
        frames = list(range(self.frame_start, self.frame_end + 1, self.frame_step)) if self.use_range else None
        head_rigs = PB._head_rigs(context, arm)[1:]
        try:                                                     # every garment, before anything changes
            garments = [_Garment(o, self.protect) for o in objs]
            _check_followers(context, garments, skins, [arm] + head_rigs)
            arm_ev = arm.evaluated_get(context.evaluated_depsgraph_get())
            for g in garments:
                g.check(arm, head_rigs, frames is not None)
                if g.bound:
                    g.bones(arm_ev)                              # the bones as they are now, too
        except PB.Refused as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        saved = _Saved(arm, garments)
        rigs = [arm] + head_rigs
        shown = (_skin_print(context, skins), _pose_print(context, rigs), _visibility(skins + rigs))
        kept = PB._Kept(context, skins, frame_change=frames is not None)

        def write_report(tally):
            arm[PB.PROP_REPORT] = PB.summary(arm, skins, objs, frames, kept, tally, True)
            arm.update_tag()                                     # what reads it follows

        try:
            try:
                kept.enable_skin(context)
                result = push_out(context, kept, arm, garments, frames, self.gap_mm, self.falloff, write_report)
            finally:
                kept.restore(context)
            arm.update_tag()                                     # giving the frame back put back the old report:
            before = _shown(context, skins, rigs, garments)      # the frame shown with it, then with the new one
            write_report(result["tally"])
            if _shown(context, skins, rigs, garments) != before:
                raise Refused("the skin, the rig or a garment changes at the frame shown once the Penetration Report "
                              "is written: something reads the report")
            for g in garments:                                   # the colours as they show, all given back
                attr = P.owned_colours(g.obj.data)
                if attr is not None and len(attr.data) == len(g.co):
                    now = np.empty(len(attr.data) * 4, np.float32)
                    attr.data.foreach_get("color", now)
                    if not np.array_equal(now, P.ramp(*g.colours, RED_MM).astype(np.float32).ravel()):
                        raise Refused(f"{g.name}'s {attr.name} colours don't hold what Push Out wrote (animated or "
                                      "driven?): it can't refresh them")
            if (_skin_print(context, skins), _pose_print(context, rigs),
                    _visibility(skins + rigs)) != shown:        # as shown, all written
                raise Refused("the skin or the rig doesn't show as it did before once the garments are pushed: "
                              "something on it depends on the garments, which Push Out can't measure")
            self.report(*self._message(arm, garments, frames, kept, result, notes, len(skins)))
        except PB.Refused as e:
            saved.restore()
            context.view_layer.update()                          # what follows the vertices follows them back
            self.report({"ERROR"}, f"{e}. Nothing was changed")
            return {"CANCELLED"}
        except Exception as e:                                   # noqa: BLE001  (given back, then said)
            saved.restore()
            context.view_layer.update()
            traceback.print_exc()
            self.report({"ERROR"}, f"Push Out failed ({type(e).__name__}: {e}). Nothing was changed")
            return {"CANCELLED"}
        return {"FINISHED"}

    def _message(self, arm, garments, frames, kept, result, notes, n_skins):
        tally, largest = result["tally"], result["largest_mm"]
        now = kept.frame[0] + kept.frame[1]
        span = f"{frames[0]}-{frames[-1]}" if frames else f"{now:g}"
        n_seeds = sum(len(g.seed_ids) for g in garments)
        moved = sum(int(g.moved.sum()) for g in garments)
        short = sum(int((g.status == U.SHORT).sum()) for g in garments)
        skipped = sum(int((g.status == U.SKIPPED).sum()) for g in garments)
        split = {"seeds": 0, "new": 0, "fixed": 0}
        for g in garments:
            for k, v in U.after(g.under_before, tally.meshes[g.name]["under"], g.seed, g.protected | g.frozen).items():
                split[k] += int(v.sum())
        totals = tally.totals()
        n_under = sum(int(g.under_before.sum()) for g in garments)
        if not n_under:
            msg = f"No garment vertex goes under the skin (frame {span}): nothing to push"
        elif not n_seeds:
            msg = (f"{n_under} garment vertices go under the skin (frame {span}), none that Push Out may move "
                   "(protected, or nearest an open edge of the skin): nothing pushed")
        else:
            free = f", {n_seeds} of them free to move" if n_seeds < n_under else ""
            msg = (f"Pushed out {moved} vertices; {n_under} went under the skin (frame {span}){free}; largest move "
                   f"{largest:.2f} mm")
        if totals["under"]:
            w = tally.worst
            msg += (f". {totals['under']} still under the skin, deepest {w['depth']:.2f} mm ({w['mesh']} vertex "
                    f"{w['vertex']} at frame {w['frame'] if w['frame'] is not None else f'{now:g}'}): "
                    f"{split['seeds']} seeds still under, {split['new']} newly under, {split['fixed']} "
                    "protected or by an open edge of the skin")
        elif n_seeds:
            msg += ". None is under the skin now"
        if short:
            notes.append(f"{short} short of the {self.gap_mm:g} mm gap")
        if skipped:
            notes.append(f"{skipped} skipped: no move brings them out, or the rig's pose can't carry it back to the "
                         "mesh")
        frozen = sum(int((g.frozen & g.under_before).sum()) for g in garments)
        if frozen:
            notes.append(f"{frozen} nearest an open edge of the skin at some frame were left in place")
        if totals["crossing_faces"]:
            notes.append(f"{totals['crossing_faces']} garment faces cross the skin with no vertex under it")
        if largest > U.WARN_MM:
            notes.append(f"a vertex moved {largest:.1f} mm: check the garment in other poses")
        if n_skins == 1:
            notes.append(f"{arm.name} has no head mesh: only the body is checked")
        bad = totals["under"] or short or skipped or notes
        return {"WARNING"} if bad else {"INFO"}, msg + (f". {'; '.join(notes)}" if notes else "")


CLASSES = (MFB_OT_push_out,)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
