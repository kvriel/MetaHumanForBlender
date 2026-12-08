"""Bake Rig Animation: key what a character's rigs write on every frame, so the face and body corrections play and
render from keys, with no handler running.

On each frame of the range, the bake sets the frame, runs the character's rigs (rig.update_rig) and reads back what
they wrote: the location, Euler rotation and scale of every bone RigLogic drives (body and face; the rigs write
Euler rotation whatever the bone's rotation mode, rig.pose_transforms), the shape-key values of each face mesh, and
the wrinkle values (wm_*) of each face mesh object. Nothing in the file changes until every frame is read: the keys
then go into actions of their own, one per animated datablock (the armature, each set of shape keys, each face mesh
object), each played by an NLA track named "MFB Bake" on that datablock. The user's actions (the face board's, the
body's, the raw attributes') are never touched. An action the bake made carries PROP_BAKE, an ID pointer to the
armature it was baked for; a new bake, or Un-bake, removes those strips and actions, and only those.

An NLA track plays under the datablock's own action, and not at all with the datablock's NLA off or another track
soloed: the bake refuses those cases (Refused, after the first frame read, before anything changes) rather than make
keys that wouldn't play.
"""
from __future__ import annotations

import time
from contextlib import ExitStack

import bpy
import numpy as np
from bpy.props import IntProperty, StringProperty

from . import game_lod, rig

PROP_BAKE = "mfb_bake"      # armature: {"start", "end"} of its bake; action: the armature it was baked for
TRACK = "MFB Bake"          # the NLA track (and strip) playing a bake action
SAME = 1e-7                 # a channel whose values stay within this is keyed once
STEP_SECONDS = 0.1          # frames read per timer tick of the modal bake, at most this long


_running = None                     # the bake in progress (modal), if any: one at a time


class Refused(Exception):
    """The bake can't make keys that play as the rig does; nothing was changed."""


def baked(arm) -> tuple[int, int] | None:
    """The frame range of the armature's bake, or None."""
    info = arm.get(PROP_BAKE)
    return (int(info["start"]), int(info["end"])) if info else None


def in_scene(arm, scene) -> bool:
    return scene.objects.get(arm.name) == arm


def problem(arm, scene) -> str:
    """Why the armature's rigs can't be baked in this scene now, or ""."""
    if arm is None or arm.type != "ARMATURE" or not arm.get(rig.PROP_RIG):
        return "Pick an assembled character"
    if not in_scene(arm, scene):
        return f"{arm.name} isn't in the scene {scene.name}: bake it from its own scene, whose frames it plays"
    if arm.get(rig.PROP_EDITING):
        return f"Finish editing the pose in the Pose Editor first: it holds the {arm[rig.PROP_EDITING]} rig still"
    if game_lod.previewing(arm):
        return ("End the Game LOD preview first (Expression Editor): the bake keys what the rig gives at the "
                "character's own LOD")
    return ""


# --------------------------------------------------------------------------- what the rigs write


def targets(arm) -> dict:
    """What the character's rigs write, after a run (rig.update_rig): the pose bone indices they drive, each set of
    shape keys of the face meshes with the face rig's mesh, and the face mesh objects with wrinkle values and the
    wrinkle property names. Only rigs that ran count."""
    bones, keys, maps = set(), {}, {}
    for kind in ("body", "head"):
        rt = rig.cached_runtime(arm, kind)
        if rt is None or rt.last_key is None:
            continue
        bones |= rig.driven_bones(rt)
        if kind == "head":
            for obj in rig.face_meshes(arm):
                key = obj.data.shape_keys
                if key is not None and key not in keys:
                    keys[key] = obj
                if obj.get("mfb_wrinkles"):
                    maps[obj] = [f"wm_{a}" for a in rt.map_attrs]
    return {"bones": sorted(bones), "keys": keys, "maps": maps}


def _key_blocks(key) -> list:
    """The shape keys the rig gives a value (all but the reference key, whose value does nothing)."""
    return [kb for kb in key.key_blocks if kb != key.reference_key]


def read(arm, what: dict) -> tuple[np.ndarray, dict, dict]:
    """What the rigs wrote, now: bone rows (location, Euler rotation, scale), shape-key values per set, wrinkle values
    per object."""
    pbs = arm.pose.bones
    n = len(pbs)
    out = []
    for prop in ("location", "rotation_euler", "scale"):
        a = np.zeros(n * 3, np.float32)
        pbs.foreach_get(prop, a)
        out.append(a.reshape(n, 3))
    bones = np.concatenate(out, axis=1)[what["bones"]]
    keys = {}
    for key in what["keys"]:
        kbs = key.key_blocks
        v = np.zeros(len(kbs), np.float32)
        kbs.foreach_get("value", v)
        keys[key] = v[[i for i, kb in enumerate(kbs) if kb != key.reference_key]]
    maps = {obj: np.float32([float(obj.get(a, 0.0)) for a in attrs]) for obj, attrs in what["maps"].items()}
    return bones, keys, maps


# --------------------------------------------------------------------------- the user's state


_TRANSFORM = ("location", "rotation_quaternion", "rotation_euler", "rotation_axis_angle", "scale")


def _floats(holder) -> dict:
    return {k: holder[k] for k in holder.keys()
            if isinstance(holder[k], (int, float)) and not isinstance(holder[k], bool)}


def _inputs(arm) -> list:
    """The objects whose state the rigs read: the armature (driver bones, raw attributes), the face board and the eye
    aim controls of boards made before the board had them."""
    board = bpy.data.objects.get(arm.get(rig.PROP_BOARD_NAME, ""))
    aim = bpy.data.objects.get(arm.get(rig.PROP_AIM_NAME, ""))
    objs = [arm, board, aim, *(aim.children if aim is not None else ())]
    return list(dict.fromkeys(o for o in objs if o is not None))


def _owned(arm) -> list:
    """The character's datablocks a bake animates: the armature, the meshes parented to it and their shape keys."""
    meshes = [o for o in arm.children if o.type == "MESH"]
    keys = [o.data.shape_keys for o in meshes if o.data.shape_keys is not None]
    return [arm, *meshes, *dict.fromkeys(keys)]


def snapshot(arm, scene) -> dict:
    """The frame, and the character as it is: what its rigs read (setting frames for the bake changes the animated
    values, and unkeyed edits would be lost) and what they last wrote (bones, shape-key values, wrinkle values, even
    edited by hand since), with the input each rig last ran with."""
    objs = []
    for obj in _inputs(arm):
        rec = {"obj": obj, "props": _floats(obj), "transform": [tuple(getattr(obj, p)) for p in _TRANSFORM]}
        if obj.pose is not None:
            rec["bones"] = [(pb.name, [tuple(getattr(pb, p)) for p in _TRANSFORM], _floats(pb))
                            for pb in obj.pose.bones]
        objs.append(rec)
    meshes = [o for o in arm.children if o.type == "MESH"]
    keys = {}
    for o in meshes:
        key = o.data.shape_keys
        if key is not None and key not in keys:
            v = np.zeros(len(key.key_blocks), np.float32)
            key.key_blocks.foreach_get("value", v)
            keys[key] = v
    wrinkles = {o: {k: o[k] for k in o.keys() if k.startswith("wm_")} for o in meshes}
    runs = {}
    for kind in ("body", "head"):
        rt = rig.cached_runtime(arm, kind)
        if rt is not None:
            written = None if rt.written is None else (rt.written[0].copy(), rt.written[1].copy())
            runs[kind] = (rt.last_key, written)
    maps = arm.get(rig.PROP_MAPS)
    return {"frame": scene.frame_current, "subframe": scene.frame_subframe, "objects": objs, "keys": keys,
            "wrinkles": wrinkles, "runs": runs, "maps": maps.to_dict() if maps is not None else None}


def restore(arm, scene, saved: dict, keep=()) -> None:
    """Back to the saved frame and the character as it was. Its rigs are told they last ran with the saved inputs (and
    wrote what they had written), so they don't run again until those change; other characters' rigs aren't run.
    `keep`: (object, property) of wrinkle values a new bake animates, kept even if the object didn't have them."""
    with rig.handlers_paused():
        scene.frame_set(saved["frame"], subframe=saved["subframe"])
        for rec in saved["objects"]:
            obj = rec["obj"]
            for p, v in zip(_TRANSFORM, rec["transform"]):
                setattr(obj, p, v)
            for k, v in rec["props"].items():
                obj[k] = v
            for name, values, props in rec.get("bones", ()):
                pb = obj.pose.bones.get(name)
                if pb is None:
                    continue
                for p, v in zip(_TRANSFORM, values):
                    setattr(pb, p, v)
                for k, v in props.items():
                    pb[k] = v
        for key, v in saved["keys"].items():
            if len(key.key_blocks) == len(v):
                key.key_blocks.foreach_set("value", v)
                key.user.update_tag()
        for obj, values in saved["wrinkles"].items():
            for k in [k for k in obj.keys() if k.startswith("wm_") and k not in values and (obj, k) not in keep]:
                del obj[k]
            for k, v in values.items():
                obj[k] = v
            obj.update_tag()
        for kind, (last, written) in saved["runs"].items():
            rt = rig.cached_runtime(arm, kind)
            if rt is not None:
                rt.last_key, rt.written = last, written
        if saved["maps"] is not None:
            arm[rig.PROP_MAPS] = saved["maps"]
        elif rig.PROP_MAPS in arm:
            del arm[rig.PROP_MAPS]
        arm.update_tag()


# --------------------------------------------------------------------------- actions


def _escape(name: str) -> str:
    return bpy.utils.escape_identifier(name)


def _plan(arm, what: dict) -> list:
    """(datablock, action name, rows) for each datablock the bake animates; a row is (data path, index, group, a
    function picking its values from the frames read)."""
    pbs = arm.pose.bones
    plan = []
    rows = []
    for col, i in enumerate(what["bones"]):
        name = _escape(pbs[i].name)
        for p, prop in enumerate(("location", "rotation_euler", "scale")):
            for axis in range(3):
                rows.append((f'pose.bones["{name}"].{prop}', axis, pbs[i].name,
                             lambda r, c=col, k=3 * p + axis: r["bones"][:, c, k]))
    if rows:
        plan.append((arm, f"MFB_bake_{arm.name}", rows))
    for key, obj in what["keys"].items():
        rows = [(f'key_blocks["{_escape(kb.name)}"].value', 0, "", lambda r, k=key, j=j: r["keys"][k][:, j])
                for j, kb in enumerate(_key_blocks(key))]
        if rows:
            plan.append((key, f"MFB_bake_{arm.name}_{obj.name}_shapes", rows))
    for obj, attrs in what["maps"].items():
        rows = [(f'["{_escape(a)}"]', 0, "Wrinkles", lambda r, o=obj, j=j: r["maps"][o][:, j])
                for j, a in enumerate(attrs)]
        if rows:
            plan.append((obj, f"MFB_bake_{arm.name}_{obj.name}_wrinkles", rows))
    return plan


def _active_paths(idb) -> set:
    """(data path, index) of each channel the datablock's own action keys."""
    ad = idb.animation_data
    act = ad.action if ad is not None else None
    if act is None:
        return set()
    fcurves = []
    slot = getattr(ad, "action_slot", None)
    if getattr(act, "layers", None) and slot is not None:
        for layer in act.layers:
            for strip in layer.strips:
                bag = strip.channelbag(slot) if hasattr(strip, "channelbag") else None
                if bag is not None:
                    fcurves += list(bag.fcurves)
    elif hasattr(act, "fcurves"):
        fcurves = list(act.fcurves)
    return {(fc.data_path, fc.array_index) for fc in fcurves}


def check_playable(arm, what: dict) -> None:
    """Raise Refused when keys on an NLA track wouldn't play what the rigs write: a datablock's NLA is off, in tweak
    mode or has another track soloed, or its own action keys channels the rigs write (it plays over NLA tracks)."""
    for key in what["keys"]:
        others = sorted({o.parent.name for o in bpy.data.objects if o.data == key.user and o.parent is not None
                         and o.parent != arm and o.parent.get(rig.PROP_RIG)})
        if others:
            raise Refused(f"The shape keys of {key.user.name} are shared with {', '.join(others)}: one set of keys "
                          f"can't play two faces. Make the mesh single-user (Object > Relations > Make Single User > "
                          f"Object & Data), then bake again")
    for idb, _, rows in _plan(arm, what):
        ad = idb.animation_data
        if ad is None:
            continue
        label = f"{idb.name} ({'shape keys of ' + idb.user.name if idb.id_type == 'KEY' else idb.id_type.lower()})"
        if ad.use_tweak_mode:
            raise Refused(f"{label} is in NLA tweak mode: leave it (Tab in the NLA editor), then bake again")
        if not ad.use_nla:
            raise Refused(f"{label} has its NLA turned off, so a bake track wouldn't play: turn it on in the NLA "
                          f"editor, then bake again")
        solo = [t.name for t in ad.nla_tracks if t.is_solo]
        if solo:
            raise Refused(f"{label} plays only its soloed NLA track {solo[0]}: un-solo it, then bake again")
        driven = {(fc.data_path, fc.array_index) for fc in ad.drivers if not fc.mute}
        by_driver = [path for path, index, _, _ in rows if (path, index) in driven]
        if by_driver:
            raise Refused(f"{label} has a driver on {by_driver[0]}, a channel the rig writes: a driver plays over "
                          f"keys, so the bake couldn't show the rig there. Remove or mute the driver, then bake again")
        own = _active_paths(idb)
        clash = [path for path, index, _, _ in rows if (path, index) in own]
        if clash:
            raise Refused(f"{label}'s own action {ad.action.name} keys {len(clash)} channels the rig writes, such as "
                          f"{clash[0]}: an action plays over NLA tracks, so the bake couldn't show the rig there. "
                          f"Remove those channels from the action, then bake again")


def _new_action(name: str, idb, arm, made: list):
    """An empty action for a datablock, marked as the armature's bake (and added to `made` at once, so a failure
    after it removes it); and its slot and the collection to add its F-curves to. Blender 4.4 and later keep F-curves
    in a slot's channel bag; earlier, in the action."""
    act = bpy.data.actions.new(name)
    made.append(("action", act))
    act[PROP_BAKE] = arm
    if hasattr(act, "slots"):
        slot = act.slots.new(id_type=idb.id_type, name=idb.name)
        strip = act.layers.new("Bake").strips.new(type="KEYFRAME")
        return act, slot, strip.channelbag(slot, ensure=True).fcurves
    return act, None, act.fcurves


def _new_fcurve(fcurves, path: str, index: int, group: str):
    for kwargs in ({"group_name": group}, {"action_group": group}, {}):
        try:
            return fcurves.new(path, index=index, **kwargs)
        except TypeError:
            continue
    raise TypeError(f"can't make an F-curve for {path}")


_LINEAR = None


def _put(fc, frames: np.ndarray, values: np.ndarray) -> None:
    """Key the values on the frames, linear in between; a channel that doesn't change gets one key."""
    global _LINEAR
    if _LINEAR is None:
        _LINEAR = bpy.types.Keyframe.bl_rna.properties["interpolation"].enum_items["LINEAR"].value
    if len(values) and float(values.max() - values.min()) <= SAME:
        frames, values = frames[:1], values[:1]
    n = len(frames)
    pts = fc.keyframe_points
    pts.add(n)
    co = np.empty(2 * n, np.float32)
    co[0::2], co[1::2] = frames, values
    pts.foreach_set("co", co)
    pts.foreach_set("interpolation", [_LINEAR] * n)
    fc.update()


def _strip(track, act, slot, start: int):
    strip = track.strips.new(TRACK, start, act)
    if slot is not None and getattr(strip, "action_slot", slot) != slot:
        strip.action_slot = slot
    return strip


def _play(idb, act, slot, start: int, end: int, made: list):
    """Play the action on the datablock from an NLA track of its own, above its other tracks (added to `made` as soon
    as it exists). Returns the track and its strip."""
    act.use_frame_range = True
    act.frame_start, act.frame_end = start, max(end, start + 1)
    ad = idb.animation_data or idb.animation_data_create()
    track = ad.nla_tracks.new()
    made.append(("track", (idb, track)))
    track.name = TRACK
    return track, _strip(track, act, slot, start)


def _bake_strips(arm) -> list:
    """(datablock, NLA track, strip) of each strip the armature's bake made, as it recorded them (arm[PROP_BAKE]
    ["strips"]: the datablock, the action made for it, and the track and strip names it gave): on one of the
    character's datablocks, the strip with the recorded names playing that action. NLA strips carry no identity of
    their own, so one the user renamed can't be told from a copy of theirs (repeated, then the bake's deleted, say):
    when the action plays there from no strip so named, raises Refused rather than guess, and nothing is removed. A
    copy of the character (Shift+D) plays copies of the actions and keeps them."""
    info = arm.get(PROP_BAKE)
    owned = _owned(arm)
    found = []
    for rec in (info.get("strips", []) if info else []):
        idb, act = rec.get("id"), rec.get("action")
        if idb is None or act is None or idb not in owned or idb.animation_data is None:
            continue
        playing = [(t, st) for t in idb.animation_data.nla_tracks for st in t.strips if st.action == act]
        ours = [(t, st) for t, st in playing if t.name == rec.get("track") and st.name == rec.get("strip")]
        if len(ours) == 1:
            found.append((idb, *ours[0]))
        elif playing:
            where = ", ".join(f"{t.name} / {st.name}" for t, st in playing)
            raise Refused(f"{act.name} plays on {idb.name} from {where}, and no strip is the one the bake made "
                          f"({rec.get('track')} / {rec.get('strip')}): give the bake's track and strip back those "
                          f"names, or delete the strips you don't want, then try again")
    return found


def _drop(arm, strips: list) -> int:
    """Remove the armature's bake record and the given bake strips, a track once it holds nothing else, and actions
    baked for the armature that nothing uses any more (a strip or object of the user's that plays one keeps it).
    Returns how many actions went."""
    acts = {strip.action for _, _, strip in strips}
    if PROP_BAKE in arm:            # the record points at the actions: a user of each until it goes
        del arm[PROP_BAKE]
    for idb, track, strip in strips:
        track.strips.remove(strip)
        if not len(track.strips):
            idb.animation_data.nla_tracks.remove(track)
    gone = 0
    for act in acts | {a for a in bpy.data.actions if a.get(PROP_BAKE) == arm}:
        if act.users == 0:
            bpy.data.actions.remove(act)
            gone += 1
    return gone


def remove(arm) -> int:
    """Remove the armature's bake. Returns how many actions went."""
    return _drop(arm, _bake_strips(arm))


def write(arm, what: dict, frames: np.ndarray, bones: np.ndarray, keys: dict, maps: dict) -> None:
    """Make the new bake's actions and tracks, then drop the old bake. If anything fails on the way, what was made
    goes and the old bake stays."""
    check_playable(arm, what)
    old = _bake_strips(arm)
    start, end = int(frames[0]), int(frames[-1])
    read_ = {"bones": bones, "keys": keys, "maps": maps}
    made = []                       # ("action", action) / ("track", (datablock, track)), as each is made
    new = []                        # (action, its name, datablock, track, strip)
    try:
        for idb, name, rows in _plan(arm, what):
            act, slot, fcurves = _new_action(name, idb, arm, made)
            for path, index, group, pick in rows:
                _put(_new_fcurve(fcurves, path, index, group), frames, pick(read_))
            track, strip = _play(idb, act, slot, start, end, made)
            new.append((act, name, idb, track, strip))
    except BaseException:
        for kind, thing in reversed(made):
            if kind == "track":
                thing[0].animation_data.nla_tracks.remove(thing[1])
            else:
                bpy.data.actions.remove(thing)
        raise
    _drop(arm, old)
    for act, name, _, track, _ in new:  # made while the old bake held the names: take them now it's gone
        act.name = name
        track.name = TRACK
    arm[PROP_BAKE] = {"start": start, "end": end,
                      "strips": [{"id": idb, "action": act, "track": track.name, "strip": strip.name}
                                 for act, _, idb, track, strip in new]}


# --------------------------------------------------------------------------- the bake


class Bake:
    """A bake in progress, one frame per step(), so the operator can show progress and stop on Esc. Nothing in the
    file changes until finish(); cancel() (or a failure) puts the frame and the character back as they were."""

    def __init__(self, arm, scene, start: int, end: int):
        if end < start:
            raise ValueError(f"The frame range ends ({end}) before it starts ({start})")
        self.arm, self.scene = arm, scene
        self.frames = np.arange(start, end + 1, dtype=np.float32)
        self.saved = snapshot(arm, scene)
        self.what = None
        self.done = 0
        self.bones, self.keys, self.maps = [], {}, {}

    def step(self) -> bool:
        """Read the next frame. False once every frame is read. After the first, raises Refused when the keys
        wouldn't play (check_playable)."""
        if self.done >= len(self.frames):
            return False
        with rig.handlers_paused():
            self.scene.frame_set(int(self.frames[self.done]))
            if self.what is None:
                for kind in ("body", "head"):       # only the rigs that run in this bake count
                    rt = rig.cached_runtime(self.arm, kind)
                    if rt is not None:
                        rt.last_key = None
            rig.update_rig(self.arm, force=True)
            first = self.what is None
            if first:
                self.what = targets(self.arm)
            bones, keys, maps = read(self.arm, self.what)
        if first:
            if not (self.what["bones"] or self.what["keys"] or self.what["maps"]):
                raise Refused(f"The rigs of {self.arm.name} didn't run: nothing to bake")
            check_playable(self.arm, self.what)
            _bake_strips(self.arm)
        self.bones.append(bones)
        for k, v in keys.items():
            self.keys.setdefault(k, []).append(v)
        for o, v in maps.items():
            self.maps.setdefault(o, []).append(v)
        self.done += 1
        return self.done < len(self.frames)

    def finish(self) -> None:
        """Write the keys and put the frame and the character back."""
        keep = ()
        try:
            write(self.arm, self.what, self.frames, np.stack(self.bones),
                  {k: np.stack(v) for k, v in self.keys.items()}, {o: np.stack(v) for o, v in self.maps.items()})
            keep = {(o, a) for o, attrs in self.what["maps"].items() for a in attrs}   # the new keys animate them
        finally:
            restore(self.arm, self.scene, self.saved, keep)

    def cancel(self) -> None:
        restore(self.arm, self.scene, self.saved)


def _armature(op, context):
    """The armature named by the operator (that one or none), else the active object, else the scene's only rig."""
    if op.armature:
        return bpy.data.objects.get(op.armature)
    arm = context.active_object
    if arm is None or not arm.get(rig.PROP_RIG):
        rigs = [o for o in context.scene.objects if o.type == "ARMATURE" and o.get(rig.PROP_RIG)]
        arm = rigs[0] if len(rigs) == 1 else arm
    return arm


def _range(op, scene) -> tuple[int, int]:
    return (op.frame_start if op.frame_start >= 0 else scene.frame_start,
            op.frame_end if op.frame_end >= 0 else scene.frame_end)


class MFB_OT_bake_rig(bpy.types.Operator):
    """Key what the body and face rigs write on every frame (bones, shape keys, wrinkle values) in actions of their
    own, so the animation plays and renders without the rig running. Esc stops it and changes nothing"""
    bl_idname = "mfb.bake_rig"
    bl_label = "Bake Rig Animation"
    bl_options = {"REGISTER", "UNDO"}

    armature: StringProperty(description="The character's armature (default: the active one)")
    frame_start: IntProperty(name="Start", default=-1, description="First frame; -1: the scene's")
    frame_end: IntProperty(name="End", default=-1, description="Last frame; -1: the scene's")

    _bake = None
    _timer = None
    _hold = None

    def _begin(self, context) -> bool:
        if _running is not None:
            self.report({"ERROR"}, f"A bake of {_running.arm.name} is running: wait for it, or press Esc, then bake "
                        f"again")
            return False
        arm = _armature(self, context)
        why = problem(arm, context.scene)
        if why:
            self.report({"ERROR"}, why)
            return False
        try:
            self._bake = Bake(arm, context.scene, *_range(self, context.scene))
        except ValueError as exc:
            self.report({"ERROR"}, str(exc))
            return False
        return True

    def _done(self) -> set:
        b = self._bake
        try:
            b.finish()
        except Exception as exc:
            self.report({"ERROR"}, f"Bake failed, nothing changed: {exc}")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Baked {b.arm.name}: frames {int(b.frames[0])}-{int(b.frames[-1])}")
        return {"FINISHED"}

    def _failed(self, exc) -> set:
        b = self._bake
        b.cancel()
        if isinstance(exc, Refused):
            self.report({"ERROR"}, f"Nothing baked: {exc}")
        else:
            self.report({"ERROR"}, f"Bake failed at frame {int(b.frames[min(b.done, len(b.frames) - 1)])}, nothing "
                                   f"changed: {exc}")
        return {"CANCELLED"}

    def execute(self, context):
        if not self._begin(context):
            return {"CANCELLED"}
        try:
            while self._bake.step():
                pass
        except Exception as exc:
            return self._failed(exc)
        return self._done()

    def invoke(self, context, event):
        global _running
        if not self._begin(context):
            return {"CANCELLED"}
        wm = context.window_manager
        _running = self._bake
        self._hold = ExitStack()            # no rig runs between ticks: another character's would at a sampled frame
        self._hold.enter_context(rig.handlers_paused())
        try:
            wm.progress_begin(0, len(self._bake.frames))
            self._timer = wm.event_timer_add(0.01, window=context.window)
            wm.modal_handler_add(self)
        except BaseException:
            try:
                self._bake.cancel()
            finally:
                self._end_modal(context)
            raise
        return {"RUNNING_MODAL"}

    def _end_modal(self, context) -> None:
        global _running
        if _running is self._bake:
            _running = None
        if self._hold is not None:
            self._hold.close()
            self._hold = None
        wm = context.window_manager
        if self._timer is not None:
            wm.event_timer_remove(self._timer)
            self._timer = None
        wm.progress_end()
        if context.area is not None:
            context.area.header_text_set(None)

    def cancel(self, context):
        """Blender ends the bake itself (another file opened, the window closed): the live rig runs again."""
        try:
            if self._bake is not None:
                self._bake.cancel()
        except ReferenceError:              # the character went with the file
            pass
        finally:
            self._end_modal(context)

    def modal(self, context, event):
        if event.type == "ESC":
            try:
                self._bake.cancel()
            finally:
                self._end_modal(context)
            self.report({"INFO"}, "Bake stopped: nothing changed")
            return {"CANCELLED"}
        if event.type != "TIMER":
            return {"RUNNING_MODAL"}
        b = self._bake
        until = time.perf_counter() + STEP_SECONDS
        try:
            more = True
            while more and time.perf_counter() < until:
                more = b.step()
        except Exception as exc:
            self._end_modal(context)
            return self._failed(exc)
        context.window_manager.progress_update(b.done)
        if context.area is not None:
            context.area.header_text_set(f"Baking {b.arm.name}: frame {b.done}/{len(b.frames)} (Esc to stop)")
        if more:
            return {"RUNNING_MODAL"}
        self._end_modal(context)
        return self._done()


class MFB_OT_unbake_rig(bpy.types.Operator):
    """Remove the character's baked actions (its own actions stay) and run the rig once"""
    bl_idname = "mfb.unbake_rig"
    bl_label = "Un-bake"
    bl_options = {"REGISTER", "UNDO"}

    armature: StringProperty(description="The character's armature (default: the active one)")

    def execute(self, context):
        arm = _armature(self, context)
        if arm is None or not arm.get(rig.PROP_RIG):
            self.report({"ERROR"}, "Pick an assembled character")
            return {"CANCELLED"}
        if _running is not None:
            self.report({"ERROR"}, f"A bake of {_running.arm.name} is running: wait for it, or press Esc, then try "
                        f"again")
            return {"CANCELLED"}
        try:
            n = remove(arm)
        except Refused as exc:
            self.report({"ERROR"}, f"Nothing removed: {exc}")
            return {"CANCELLED"}
        try:
            rig.update_rig(arm, force=True)
        except rig.RigUpdateError as exc:
            self.report({"WARNING"}, f"Removed {n} baked actions of {arm.name}; the rig then failed: {exc}")
            return {"FINISHED"}
        self.report({"INFO"}, f"Removed {n} baked actions of {arm.name}")
        return {"FINISHED"}


CLASSES = (MFB_OT_bake_rig, MFB_OT_unbake_rig)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister() -> None:
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
