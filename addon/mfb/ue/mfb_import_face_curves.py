"""Unreal Editor script: add face animation curves exported from Blender to an Animation Sequence.

MetaHuman for Blender's Export to Unreal writes <name>_face_curves.json and copies this script next
to it. In Unreal, select the Animation Sequence to change in the Content Browser, then in the Output
Log, with the command box set to Cmd, run
    py "<path>/mfb_import_face_curves.py" "<path>/<name>_face_curves.json"
or, with the box set to Python, the same line without "py". The script needs the JSON path as its
argument, so Tools > Execute Python Script, which passes none, can't run it.

Every selected Animation Sequence gets the curves and is saved. Existing curves of the same name
are replaced. The whole file is checked first: a file the script can't use changes nothing.
Curve names follow the MetaHuman face (CTRL_expressions_<control>).
From other scripts: import this file and call add_face_curves(sequence, json_path).
"""
import json
import math
import struct
import sys

import unreal

FORMAT = "mfb_face_curves"   # the file's "format", as export_ue.FACE_CURVES_FORMAT writes it
VERSION = 1                  # the newest "version" this script reads (export_ue.FACE_CURVES_VERSION)
USAGE = 'Usage: py "<path>/mfb_import_face_curves.py" "<path>/<name>_face_curves.json"'
MAX_NAME = 1023              # UTF-16 units in an FName (NAME_SIZE 1024 in UE's NameTypes.h, with the terminator)
MAX_FRAMES = 2 ** 31 - 1     # FFrameNumber holds an int32


def _number(v) -> bool:
    """A finite int or float (JSON's NaN and Infinity, and booleans, are not)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    try:
        return math.isfinite(float(v))
    except OverflowError:
        return False


def _f32(v: float) -> float:
    """`v` as Unreal stores a curve key (AddFloatCurveKeys takes 32-bit floats). OverflowError if it doesn't fit."""
    return struct.unpack("<f", struct.pack("<f", v))[0]


def load_face_curves(json_path: str) -> tuple:
    """Read and check a face curves file. Returns (times in seconds, {curve name: values}).

    Raises ValueError, saying what is wrong, for a file this script can't use, and OSError when the
    file can't be read. Files exported before the format was versioned have neither "format" nor
    "version" and are read as version 1. Times and values are also checked as Unreal will store
    them (32-bit floats): two times that would become one key, or a value too large, are refused.
    They are returned as read, so the length the sequence grows to is worked out from the time
    written in the file (its 32-bit rounding can land just past a frame).
    """
    with open(json_path, encoding="utf-8") as f:
        try:
            data = json.load(f)
        except ValueError as exc:
            raise ValueError(f"not a JSON file ({exc})") from None
    if not isinstance(data, dict):
        raise ValueError('not a face curves file: it should hold "times" and "curves"')
    fmt = data.get("format", FORMAT)
    if fmt != FORMAT:
        raise ValueError(f"not a face curves file (format {fmt!r})")
    version = data.get("version", 1)
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise ValueError(f"unknown face curves version {version!r}")
    if version > VERSION:
        raise ValueError(f"face curves version {version} comes from a newer MetaHuman for Blender, and this "
                         f"script reads up to version {VERSION}: use the mfb_import_face_curves.py exported with it")
    times = data.get("times")
    if not isinstance(times, list) or not times:
        raise ValueError('no samples: "times" is missing or empty')
    if not all(_number(t) for t in times):
        raise ValueError('"times" holds a value that is not a finite number')
    try:
        times32 = [_f32(t) for t in times]
    except OverflowError:
        raise ValueError('"times" holds a value too large for Unreal') from None
    # 32-bit rounding keeps order, so increasing after it means increasing before it too
    if times32[0] < 0 or any(b <= a for a, b in zip(times32, times32[1:])):
        raise ValueError('"times" must start at 0 or later and keep increasing, at the precision Unreal keeps')
    curves = data.get("curves")
    if not isinstance(curves, dict) or not curves:
        raise ValueError('no curves: "curves" is missing or empty')
    seen = {}       # Unreal's curve names (FName) ignore case: two that differ only by case would be one curve
    out = {}
    for name, values in curves.items():
        if not name:
            raise ValueError("a curve has no name")
        if name.lower() == "none":    # FName "None" is NAME_None, which Unreal refuses as a curve
            raise ValueError(f"a curve is named {name}, which Unreal can't use as a curve name")
        if len(name.encode("utf-16-le")) // 2 > MAX_NAME:
            raise ValueError(f"a curve name is longer than Unreal allows ({name[:40]}...)")
        if name.lower() in seen:
            raise ValueError(f"curves {seen[name.lower()]} and {name} would be the same curve in Unreal, "
                             f"which ignores case in names")
        seen[name.lower()] = name
        if not isinstance(values, list) or len(values) != len(times):
            count = len(values) if isinstance(values, list) else "no list of"
            raise ValueError(f"curve {name} has {count} values for {len(times)} times")
        if not all(_number(v) for v in values):
            raise ValueError(f"curve {name} holds a value that is not a finite number")
        try:
            for v in values:
                _f32(v)
        except OverflowError:
            raise ValueError(f"curve {name} holds a value too large for Unreal") from None
        out[name] = [float(v) for v in values]
    return [float(t) for t in times], out


def add_face_curves(seq, json_path: str) -> int:
    """Add (or replace) every curve from the JSON on `seq`. Returns the number of curves.

    The file, and the length `seq` must grow to, are checked before `seq` is changed: a file that
    can't be used raises ValueError.
    """
    times, curves = load_face_curves(json_path)
    return _add_curves(seq, times, curves, _frames_needed(seq, times[-1]))


def _add_curves(seq, times: list, curves: dict, frames: int) -> int:
    """Lengthen `seq` to `frames` (0: long enough already), then add the curves and save it."""
    lib = unreal.AnimationLibrary
    if frames:
        ctrl = seq.get_editor_property("controller")
        ctrl.open_bracket(unreal.Text("Fit length for face curves"), False)
        ctrl.set_number_of_frames(unreal.FrameNumber(frames), False)
        ctrl.close_bracket(False)
    float_type = unreal.RawCurveTrackTypes.RCT_FLOAT
    for name, values in curves.items():
        if lib.does_curve_exist(seq, name, float_type):
            lib.remove_curve(seq, name, False)
        lib.add_curve(seq, name, float_type, False)
        lib.add_float_curve_keys(seq, name, times, values)
    unreal.EditorAssetLibrary.save_loaded_asset(seq)
    return len(curves)


def _frames_needed(seq, seconds: float) -> int:
    """The frame count that makes the sequence at least `seconds` long at its own frame rate, or 0 when
    it is long enough. ValueError past what Unreal's frame numbers hold."""
    lib = unreal.AnimationLibrary
    length = lib.get_sequence_length(seq)
    if length >= seconds - 1e-4:
        return 0
    frames = max(lib.get_num_frames(seq), 1)
    fps = frames / length if length > 0 else 30.0
    needed = int(math.ceil(seconds * fps - 1e-6))
    if needed > MAX_FRAMES:
        raise ValueError(f"{seq.get_name()} would need {needed} frames for {seconds:g} seconds, "
                         f"more than Unreal allows")
    return needed


def main(json_path: str) -> None:
    try:
        times, curves = load_face_curves(json_path)
    except (OSError, ValueError) as exc:
        unreal.log_error(f"{json_path}: {exc}. Nothing was changed")
        return
    assets = [a for a in unreal.EditorUtilityLibrary.get_selected_assets() if isinstance(a, unreal.AnimSequence)]
    if not assets:
        unreal.log_error("Select an Animation Sequence in the Content Browser first")
        return
    try:            # every sequence is checked before the first one changes
        plan = [(seq, _frames_needed(seq, times[-1])) for seq in assets]
    except ValueError as exc:
        unreal.log_error(f"{exc}. Nothing was changed")
        return
    for seq, frames in plan:
        with unreal.ScopedEditorTransaction("Import face curves"):
            n = _add_curves(seq, times, curves, frames)
        unreal.log(f"Added {n} face curves to {seq.get_name()}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        unreal.log_error(USAGE)
    else:
        main(sys.argv[1])
