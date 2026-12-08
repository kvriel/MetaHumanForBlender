"""Headless test of the add-on's registration and preferences. Needs no Epic data.

    blender -b --factory-startup --python-exit-code 1 --python tests/blender_prefs_test.py

Registers and unregisters the add-on twice and checks, each time: no top-bar menu, no Open Tool, Check for Updates
or About operator, the six tool panels in the sidebar tab, the four environment checks (no conflicting add-ons
check), what Copy Details copies, what the preferences draw, and that unregistering leaves nothing behind. The
extensions platform review asked for those removals (#23).
"""
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "addon"))

import mfb  # noqa: E402
from mfb.blender import menu  # noqa: E402

PANELS = ("MFB_PT_assembler", "MFB_PT_face", "MFB_PT_expression", "MFB_PT_pose", "MFB_PT_groom", "MFB_PT_export")
ROWS = ["Blender version", "numpy", "Add-on data files", "Platform"]
results = []


def check(label, cond, detail=""):
    results.append(bool(cond))
    print(f"[{'PASS' if cond else 'FAIL'}] {label}{(' - ' + str(detail)) if detail != '' else ''}")


def topbar_callbacks():
    """Draw functions the add-on appended to Blender's top bar."""
    return [f for f in bpy.types.TOPBAR_MT_editor_menus._dyn_ui_initialize()
            if getattr(f, "__module__", "").startswith("mfb")]


class Recorder:
    """Stands in for a UILayout: records the operators and the label texts a draw function adds."""

    def __init__(self, ops, labels):
        object.__setattr__(self, "ops", ops)
        object.__setattr__(self, "labels", labels)

    def __getattr__(self, name):
        def call(*args, **kw):
            if name == "operator":
                self.ops.append(args[0])
            elif name == "label":
                self.labels.append(kw.get("text", ""))
            return self
        return call

    def __setattr__(self, name, value):
        pass                                     # operator properties (.doc, .url)


for cycle in (1, 2):
    mfb.register()
    ops = set(dir(bpy.ops.mfb))
    check(f"#{cycle} no top-bar menu", not hasattr(bpy.types, "MFB_MT_main") and not topbar_callbacks())
    check(f"#{cycle} no Open Tool, Check for Updates or About operator",
          not {"open_tool", "check_updates", "about"} & ops, sorted(ops & {"open_tool", "check_updates", "about"}))
    check(f"#{cycle} Copy Details and Documentation operators registered", {"copy_about", "open_doc"} <= ops)
    panels = [getattr(bpy.types, p, None) for p in PANELS]
    check(f"#{cycle} the six tool panels are in the 3D Viewport sidebar, tab MetaHuman",
          all(p is not None and (p.bl_space_type, p.bl_region_type, p.bl_category) == ("VIEW_3D", "UI", "MetaHuman")
              for p in panels), [p for p, c in zip(PANELS, panels) if c is None])
    rows = [r[0] for r in menu.environment_report()]
    check(f"#{cycle} environment checks: Blender version, numpy, data files, platform", rows == ROWS, rows)
    lines = menu.about_lines()
    check(f"#{cycle} Copy Details: the version, then one line per check",
          lines[0] == f"MetaHuman for Blender {menu.addon_version()}" and [l.split(":")[0] for l in lines[1:]] == ROWS
          and "conflict" not in " ".join(lines).lower(), lines)
    drawn, labels = [], []
    menu.MFB_AddonPreferences.draw(type("Prefs", (), {"layout": Recorder(drawn, labels), "library": ""})(),
                                   bpy.context)
    check(f"#{cycle} preferences offer Copy Details, Documentation and the licence",
          drawn == ["mfb.copy_about", "mfb.open_doc", "wm.url_open"], drawn)
    check(f"#{cycle} preferences show the version, then the four checks",
          labels[:1] == [f"MetaHuman for Blender {menu.addon_version()}"] and labels[1::2] == ROWS, labels)
    mfb.unregister()
    ops = set(dir(bpy.ops.mfb))
    check(f"#{cycle} unregister leaves no panel, operator or top-bar entry",
          not any(hasattr(bpy.types, p) for p in PANELS) and not {"copy_about", "open_doc"} & ops
          and not topbar_callbacks() and not hasattr(bpy.types.Scene, "mfb_assembler"))

manifest = (ROOT / "addon" / "mfb" / "blender_manifest.toml").read_text(encoding="utf-8")
permissions = manifest.split("[permissions]", 1)[1] if "[permissions]" in manifest else ""
check("the manifest asks for no network access", "network" not in permissions, permissions.strip())

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
