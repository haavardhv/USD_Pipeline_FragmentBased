"""Mz Fragment Export: publishes each collection under a collection named Export as one data file of a geo
fragment, the file mz_fragment_rop writes in Houdini, checked by the same code. See README.md."""
import bpy

if hasattr(bpy.utils, "expose_bundled_modules"):
    bpy.utils.expose_bundled_modules()               # Blender's own pxr, also when run as the bpy package

from . import ui  # noqa: E402


def register():
    ui.register()


def unregister():
    ui.unregister()
