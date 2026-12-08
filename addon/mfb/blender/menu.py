"""Add-on preferences: the MetaHumans directory, the version, environment checks, the guide and the licence."""
from __future__ import annotations

import sys
from pathlib import Path

import bpy
from bpy.props import StringProperty

ADDON_DIR = Path(__file__).resolve().parents[1]
PACKAGE = __package__.rsplit(".", 1)[0]          # "mfb" or "bl_ext.<repo>.mfb"
LICENSE_URL = "https://www.gnu.org/licenses/gpl-3.0.html"
MIN_BLENDER = (4, 2, 0)


def addon_version() -> str:
    manifest = ADDON_DIR / "blender_manifest.toml"
    for line in manifest.read_text(encoding="utf-8").splitlines() if manifest.exists() else []:
        if line.startswith("version"):
            return line.split("=", 1)[1].strip().strip('"')
    return "0.0.0"


def environment_report() -> list[tuple[str, bool, str]]:
    """(check, ok, detail) rows: Blender version, numpy, bundled data, platform."""
    rows = []
    rows.append(("Blender version", bpy.app.version >= MIN_BLENDER,
                 f"{bpy.app.version_string} (needs {'.'.join(map(str, MIN_BLENDER))} or later)"))
    try:
        import numpy
        rows.append(("numpy", True, numpy.__version__))
    except ImportError:
        rows.append(("numpy", False, "not found; Blender normally bundles it"))
    data = ADDON_DIR / "data" / "wrinkle_masks.json"
    rows.append(("Add-on data files", data.exists(), data.name))
    rows.append(("Platform", True, f"{sys.platform}, Python {sys.version.split()[0]} (pure Python, no binaries)"))
    return rows


def about_lines() -> list[str]:
    """What Copy Details puts on the clipboard: the version, then one line per environment check."""
    return [f"MetaHuman for Blender {addon_version()}"] + [
        f"{name}: {'ok' if ok else 'PROBLEM'} - {detail}" for name, ok, detail in environment_report()]


def _prefs():
    addon = bpy.context.preferences.addons.get(PACKAGE)
    return addon.preferences if addon else None


class MFB_AddonPreferences(bpy.types.AddonPreferences):
    bl_idname = PACKAGE

    library: StringProperty(
        name="MetaHumans Directory", subtype="DIR_PATH",
        description="Folder with your exported MetaHumans (one sub-folder per character); "
                    "the Character Assembler remembers it between sessions")

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "library")
        box = layout.box()
        box.label(text=f"MetaHuman for Blender {addon_version()}", icon="INFO")
        for name, ok, detail in environment_report():
            row = box.row()
            row.label(text=name, icon="CHECKMARK" if ok else "ERROR")
            row.label(text=detail)
        box.operator("mfb.copy_about", icon="COPYDOWN")
        row = layout.row()
        row.operator("mfb.open_doc", text="Documentation", icon="HELP").doc = "docs/GUIDE.md"
        row.operator("wm.url_open", text="Licence (GPL-3.0, gnu.org)", icon="URL").url = LICENSE_URL


class MFB_OT_copy_about(bpy.types.Operator):
    """Copy version and environment details to the clipboard, for support requests"""
    bl_idname = "mfb.copy_about"
    bl_label = "Copy Details"

    def execute(self, context):
        context.window_manager.clipboard = "\n".join(about_lines())
        self.report({"INFO"}, "Details copied")
        return {"FINISHED"}


class MFB_OT_open_doc(bpy.types.Operator):
    """Open a document that ships with the add-on"""
    bl_idname = "mfb.open_doc"
    bl_label = "Open Document"

    doc: StringProperty()

    def execute(self, context):
        path = ADDON_DIR / self.doc
        if not path.exists():
            self.report({"ERROR"}, f"{self.doc} is missing from the add-on")
            return {"CANCELLED"}
        bpy.ops.wm.path_open(filepath=str(path))
        return {"FINISHED"}


CLASSES = (MFB_AddonPreferences, MFB_OT_copy_about, MFB_OT_open_doc)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    rows = environment_report()
    if not all(ok for _, ok, _ in rows):
        print("[mfb] environment check:", "; ".join(f"{n}: {'ok' if ok else 'PROBLEM'} - {d}" for n, ok, d in rows))


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
