"""Lets the tools run from a conda environment without activating it.

The right-click entries start the environment's pythonw.exe directly, so nothing has set PATH the
way `conda activate` would. On Windows, in a conda environment, this adds the environment's DLL
folders to the search path, in activation order. Anywhere else (a pip venv, Linux) it does nothing.
Import it before PySide6 and pxr.
"""
import os
import sys


def _fix():
    if sys.platform != "win32" or not os.path.isdir(os.path.join(sys.prefix, "conda-meta")):
        return
    lib = os.path.join(sys.prefix, "Library")
    folders = [sys.prefix, os.path.join(lib, "mingw-w64", "bin"), os.path.join(lib, "usr", "bin"),
               os.path.join(lib, "bin"), os.path.join(sys.prefix, "Scripts")]
    folders = [d for d in folders if os.path.isdir(d)]
    os.environ["PATH"] = os.pathsep.join(folders + [os.environ.get("PATH", "")])
    for d in folders:
        os.add_dll_directory(d)


_fix()


if __name__ == "__main__":                       # setup_viewport.bat: python conda_env.py --check
    try:
        from pxr import Usd
        from PySide6.QtWidgets import QApplication  # noqa: F401
        from pxr.Usdviewq import qt
        from pxr.Usdviewq.stageView import StageView  # noqa: F401
        import OpenGL  # noqa: F401
    except Exception as ex:
        print(f"The viewport won't work in this environment: {ex}")
        sys.exit(1)
    if qt.PySideModule != "PySide6":
        print(f"usdview here was built for {qt.PySideModule}; the tools use PySide6.")
        sys.exit(1)
    print("OpenUSD %d.%02d with usdview, Python %d.%d" % (Usd.GetVersion()[1:] + sys.version_info[:2]))
