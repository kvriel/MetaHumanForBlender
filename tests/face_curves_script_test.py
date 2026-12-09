"""Plain Python test of the Unreal script addon/mfb/ue/mfb_import_face_curves.py, with a stand-in
for Unreal's `unreal` module that records what the script does to an Animation Sequence.

python tests/face_curves_script_test.py

Checks that the script reads face curves files with and without "format"/"version", that a file it
can't use changes no sequence (curves, length, saving), that run without an argument it logs its
usage, and that its FORMAT/VERSION are the ones export_ue.py writes.
"""
import ast
import contextlib
import importlib.util
import json
import runpy
import shutil
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "addon" / "mfb" / "ue" / "mfb_import_face_curves.py"
EXPORTER = ROOT / "addon" / "mfb" / "blender" / "export_ue.py"
results = []
sys.stdout.reconfigure(errors="backslashreplace")   # messages may quote curve names a console can't show


def check(label, cond, detail=""):
    results.append(bool(cond)); print(f"[{'PASS' if cond else 'FAIL'}] {label}{' - ' + detail if detail else ''}")


# --- a stand-in for the parts of Unreal's Python API the script uses ---
LOG = []          # ("error" | "info", message)
SELECTED = []     # what the Content Browser has selected


class Seq:
    """An Animation Sequence: its curves ({name: [(time, value)]}), length, frames and saves."""
    def __init__(self, name, curves=None, length=1.0, frames=30):
        self.name, self.curves, self.length, self.frames, self.saves = name, dict(curves or {}), length, frames, 0
        self.controller = types.SimpleNamespace(open_bracket=lambda *a: None, close_bracket=lambda *a: None,
                                                set_number_of_frames=self._set_frames)

    def _set_frames(self, n, _undo):
        self.length, self.frames = self.length * n / self.frames, n

    def get_editor_property(self, name):
        assert name == "controller"
        return self.controller

    def get_name(self):
        return self.name

    def state(self):
        return (sorted((k, tuple(v)) for k, v in self.curves.items()), self.length, self.frames, self.saves)


class AnimationLibrary:
    get_sequence_length = staticmethod(lambda seq: seq.length)
    get_num_frames = staticmethod(lambda seq: seq.frames)
    does_curve_exist = staticmethod(lambda seq, name, _t: name in seq.curves)

    @staticmethod
    def remove_curve(seq, name, _undo):
        del seq.curves[name]

    @staticmethod
    def add_curve(seq, name, _t, _undo):
        seq.curves[name] = []

    @staticmethod
    def add_float_curve_keys(seq, name, times, values):
        assert all(type(t) is float for t in times) and all(type(v) is float for v in values)
        seq.curves[name] = list(zip(times, values))


def _save(seq):
    seq.saves += 1


unreal = types.ModuleType("unreal")
unreal.AnimationLibrary = AnimationLibrary
unreal.RawCurveTrackTypes = types.SimpleNamespace(RCT_FLOAT="float")
unreal.EditorAssetLibrary = types.SimpleNamespace(save_loaded_asset=_save)
unreal.EditorUtilityLibrary = types.SimpleNamespace(get_selected_assets=lambda: list(SELECTED))
unreal.AnimSequence = Seq
unreal.ScopedEditorTransaction = lambda _label: contextlib.nullcontext()
unreal.Text = str


def _frame_number(n):
    """FFrameNumber holds an int32."""
    if not -2 ** 31 <= n < 2 ** 31:
        raise OverflowError(f"{n} doesn't fit an int32")
    return n


unreal.FrameNumber = _frame_number
unreal.log_error = lambda m: LOG.append(("error", m))
unreal.log = lambda m: LOG.append(("info", m))
sys.modules["unreal"] = unreal

spec = importlib.util.spec_from_file_location("mfb_import_face_curves", SCRIPT)
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)

tmp = Path(tempfile.mkdtemp(prefix="mfb_face_curves_"))


def write(name, data) -> str:
    """A file holding `data`: text as is, anything else as JSON."""
    p = tmp / name
    p.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return str(p)


def old_seq():
    """A sequence that already has a jawOpen curve and a curve of its own."""
    return Seq("A_Face", {"CTRL_expressions_jawOpen": [(0.0, 0.5)], "Other": [(0.0, 1.0)]})


def current(**over):
    data = {"format": "mfb_face_curves", "version": 1, "fps": 24.0, "frame_start": 1, "frame_end": 3,
            "times": [0.0, 1 / 24, 2 / 24],
            "curves": {"CTRL_expressions_jawOpen": [0.0, 0.5, 1], "CTRL_expressions_browRaiseInL": [0, 0, 0.25]}}
    data.update(over)
    return data


try:
    # --- files it reads ---
    times, curves = mod.load_face_curves(write("current.json", current()))
    check("reads a current file", len(times) == 3 and curves["CTRL_expressions_jawOpen"] == [0.0, 0.5, 1.0]
          and all(type(v) is float for v in curves["CTRL_expressions_jawOpen"]), f"{len(curves)} curves")
    legacy = current(); del legacy["format"], legacy["version"]
    times, curves = mod.load_face_curves(write("legacy.json", legacy))
    check("reads a file from before the format was versioned (no format, no version)", len(curves) == 2)
    one = current(times=[0.0], curves={"CTRL_expressions_jawOpen": [0.3]})
    check("reads a single-frame file", mod.load_face_curves(write("one.json", one))[0] == [0.0])

    seq = old_seq()
    n = mod.add_face_curves(seq, write("current.json", current()))
    check("add_face_curves replaces its curves, keeps the others and saves once",
          n == 2 and seq.curves["CTRL_expressions_jawOpen"] == [(0.0, 0.0), (1 / 24, 0.5), (2 / 24, 1.0)]
          and seq.curves["Other"] == [(0.0, 1.0)] and "CTRL_expressions_browRaiseInL" in seq.curves
          and seq.saves == 1, ", ".join(sorted(seq.curves)))
    # 37 samples at 30 fps end at 1.2 s, which a 32-bit float holds as 1.2000000476...: 36 frames, not 37
    at30 = Seq("At30", length=1.0, frames=30)
    mod.add_face_curves(at30, write("at30.json", current(
        times=[round(i / 30, 6) for i in range(37)], curves={"CTRL_expressions_jawOpen": [0.0] * 37})))
    check("a sequence ending on a frame is lengthened to that frame, not one past it",
          at30.frames == 36, f"{at30.frames} frames")
    long_seq = Seq("Short", length=0.5, frames=15)
    mod.add_face_curves(long_seq, write("long.json", current(times=[0.0, 1.0, 2.0])))
    check("a sequence shorter than the curves is lengthened at its own frame rate",
          long_seq.frames == 60 and abs(long_seq.length - 2.0) < 1e-9, f"{long_seq.frames} frames")

    # --- files it refuses, and that change nothing ---
    bad = {
        "not JSON": "{ times: ",
        "a list, not an object": [1, 2, 3],
        "another format": current(format="something_else"),
        "a newer version": current(version=2),
        "a version as text": current(version="1"),
        "a version true": current(version=True),
        "version 0": current(version=0),
        "no times": {k: v for k, v in current().items() if k != "times"},
        "no samples": current(times=[], curves={"CTRL_expressions_jawOpen": []}),
        "a time that is text": current(times=[0.0, "x", 0.1]),
        "a time NaN": '{"times": [0.0, NaN, 0.1], "curves": {"c": [0, 0, 0]}}',
        "times going back": current(times=[0.0, 0.2, 0.1]),
        "two equal times": current(times=[0.0, 0.1, 0.1]),
        "a negative start": current(times=[-0.1, 0.0, 0.1]),
        "no curves": {k: v for k, v in current().items() if k != "curves"},
        "empty curves": current(curves={}),
        "curves as a list": current(curves=[[0, 0, 0]]),
        "a curve one value short": current(curves={"CTRL_expressions_jawOpen": [0.0, 0.5]}),
        "a curve that is not a list": current(curves={"CTRL_expressions_jawOpen": 0.5}),
        "a value null": current(curves={"CTRL_expressions_jawOpen": [0.0, None, 1.0]}),
        "a value that is text": current(curves={"CTRL_expressions_jawOpen": [0.0, "0.5", 1.0]}),
        "a value true": current(curves={"CTRL_expressions_jawOpen": [0.0, True, 1.0]}),
        "a value Infinity": '{"times": [0.0, 0.1], "curves": {"c": [0.0, Infinity]}}',
        "a value too large for a float": '{"times": [0.0, 0.1], "curves": {"c": [0.0, 1' + "0" * 400 + ']}}',
        "a curve with no name": current(curves={"": [0.0, 0.5, 1.0]}),
        # Unreal keeps 32-bit floats: these two times would be one key, and this value infinite
        "two times equal at 32-bit precision": current(times=[0.0, 1.0, 1.00000001]),
        "a time too large for 32 bits": current(times=[0.0, 1.0, 1e39]),
        "a value too large for 32 bits": current(curves={"CTRL_expressions_jawOpen": [0.0, 1e39, 1.0]}),
        # Unreal's curve names ignore case: the second would replace the first
        "two names that differ only by case": current(curves={"CTRL_expressions_jawOpen": [0, 0.5, 1],
                                                               "ctrl_expressions_jawopen": [1, 0.5, 0]}),
        "a name longer than Unreal's": current(curves={"C" * 1024: [0.0, 0.5, 1.0]}),
        # 512 characters outside the BMP: 1024 UTF-16 units in Unreal, after a good curve
        "a name too long in UTF-16 units": current(curves={"CTRL_expressions_jawOpen": [0, 0.5, 1],
                                                            "\U0001F600" * 512: [0.0, 0.5, 1.0]}),
        "a curve named None, after a good one": current(curves={"CTRL_expressions_jawOpen": [0, 0.5, 1],
                                                                 "None": [0.0, 0.5, 1.0]}),
        "a curve named none": current(curves={"none": [0.0, 0.5, 1.0]}),
        # the first curve is fine: nothing may be written before the bad one is found
        "a bad curve after a good one": current(curves={"CTRL_expressions_jawOpen": [0, 0.5, 1],
                                                        "CTRL_expressions_x": [0, 0.5]}),
    }
    for label, data in bad.items():
        path = write("bad.json", data)
        seq = old_seq(); before = seq.state()
        try:
            mod.load_face_curves(path)
            refused, msg = False, "accepted"
        except ValueError as exc:
            refused, msg = True, str(exc)
        try:
            mod.add_face_curves(seq, path)
            raised = False
        except ValueError:
            raised = True
        check(f"refuses {label}, and the sequence is unchanged", refused and raised and seq.state() == before, msg)
    newer = None
    try:
        mod.load_face_curves(write("newer.json", current(version=2)))
    except ValueError as exc:
        newer = str(exc)
    check("a newer file says which script to use", newer and "newer" in newer and "exported with it" in newer, newer)

    # a duration past Unreal's frame numbers (int32) at the sequence's frame rate
    huge = write("huge.json", current(times=[0.0, 1e8], curves={"CTRL_expressions_jawOpen": [0.0, 1.0]}))
    s30 = Seq("At30", {"CTRL_expressions_jawOpen": [(0.0, 0.5)]}, length=1.0, frames=30)
    before = s30.state()
    try:
        mod.add_face_curves(s30, huge); raised = ""
    except ValueError as exc:
        raised = str(exc)
    check("refuses a duration past Unreal's frame numbers, and the sequence is unchanged",
          raised and s30.state() == before, raised)

    # --- main(), as the Output Log runs it ---
    LOG.clear(); a, b = old_seq(), old_seq(); SELECTED[:] = [a, b]
    before = (a.state(), b.state())
    mod.main(write("bad.json", current(version=2)))
    check("main: a bad file logs an error and changes no selected sequence",
          (a.state(), b.state()) == before and LOG and LOG[-1][0] == "error" and "Nothing was changed" in LOG[-1][1],
          LOG[-1][1] if LOG else "nothing logged")
    LOG.clear()
    mod.main(str(tmp / "missing.json"))
    check("main: a missing file logs an error instead of a traceback", LOG and LOG[-1][0] == "error"
          and (a.state(), b.state()) == before, LOG[-1][1] if LOG else "nothing logged")
    LOG.clear(); SELECTED[:] = []
    mod.main(write("current.json", current()))
    check("main: nothing selected logs an error", LOG == [("error", "Select an Animation Sequence in the Content Browser first")])
    LOG.clear(); SELECTED[:] = [a, b]
    mod.main(write("current.json", current()))
    check("main: every selected sequence gets the curves and is saved",
          a.saves == b.saves == 1 and len(a.curves["CTRL_expressions_jawOpen"]) == 3
          and len(b.curves["CTRL_expressions_jawOpen"]) == 3 and [k for k, _ in LOG] == ["info", "info"])

    # 1e8 s fits at 15 fps (1.5e9 frames) and not at 30 fps (3e9): the first must not be saved either
    LOG.clear(); s15 = Seq("At15", {"CTRL_expressions_jawOpen": [(0.0, 0.5)]}, length=1.0, frames=15)
    s30 = Seq("At30", {"CTRL_expressions_jawOpen": [(0.0, 0.5)]}, length=1.0, frames=30)
    SELECTED[:] = [s15, s30]; before = (s15.state(), s30.state())
    mod.main(huge)
    check("main: one selected sequence can't take the length: none is changed",
          (s15.state(), s30.state()) == before and LOG and LOG[-1][0] == "error"
          and "Nothing was changed" in LOG[-1][1], LOG[-1][1] if LOG else "nothing logged")

    # --- run as the Output Log runs it, without the JSON path ---
    LOG.clear(); argv = sys.argv
    try:
        sys.argv = [str(SCRIPT)]
        runpy.run_path(str(SCRIPT), run_name="__main__")
        no_arg = None
    except Exception as exc:   # IndexError before the fix
        no_arg = exc
    finally:
        sys.argv = argv
    check("run without the JSON path: logs its usage, no traceback",
          no_arg is None and LOG == [("error", mod.USAGE)], repr(no_arg) if no_arg else "")

    # --- the exporter writes what the script reads ---
    consts = {}
    for node in ast.parse(EXPORTER.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            if node.targets[0].id in ("FACE_CURVES_FORMAT", "FACE_CURVES_VERSION"):
                consts[node.targets[0].id] = ast.literal_eval(node.value)
    check("export_ue.py writes the format and version the script reads",
          consts == {"FACE_CURVES_FORMAT": mod.FORMAT, "FACE_CURVES_VERSION": mod.VERSION}, str(consts))
except Exception:
    import traceback
    traceback.print_exc()
    results.append(False)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if results and all(results) else 1)
