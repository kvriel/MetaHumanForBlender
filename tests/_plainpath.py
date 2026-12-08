"""Lets plain-Python tests import mfb.dna and mfb.core without Blender.

mfb/__init__.py imports the Blender layer, which needs bpy. When bpy can't be imported, this registers an empty
mfb package over addon/mfb, so `from mfb.dna...` and `from mfb.core...` load without running mfb/__init__.py.
Inside Blender it does nothing: the real package is imported. Import it before the first `mfb` import.
"""
import sys
import types
from pathlib import Path

ADDON = Path(__file__).resolve().parents[1] / "addon"

if "mfb" not in sys.modules:
    try:
        import bpy  # noqa: F401  (a bpy that is found but can't load, e.g. Blender's scripts/modules alone, fails too)
    except ImportError:
        _pkg = types.ModuleType("mfb")
        _pkg.__path__ = [str(ADDON / "mfb")]
        sys.modules["mfb"] = _pkg
