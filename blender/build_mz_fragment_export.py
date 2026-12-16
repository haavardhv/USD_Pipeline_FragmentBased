"""Builds the Blender extension blender/dist/mz_fragment_export-<version>.zip.

The add-on is blender/mz_fragment_export/, plus fragment_publish.py from houdini/src/mz_fragment_rop/: the
checks and tags it shares with mz_fragment_rop. There is one copy of that file, and this puts it into the
zip, the way build_mz_fragment_rop.py puts it into the HDA. Any Python 3.11 or later:

    python V:/Projects_Havard/2026/USD_RND/USD_Pipeline_FragmentBased/blender/build_mz_fragment_export.py

Install the zip in Blender: drag it into the window, or Edit > Preferences > Get Extensions > Install from Disk.
"""
import os
import sys
import tomllib
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ADDON = os.path.join(HERE, "mz_fragment_export")
SHARED = os.path.normpath(os.path.join(HERE, "..", "houdini", "src", "mz_fragment_rop", "fragment_publish.py"))
OUT_DIR = os.path.join(HERE, "dist")


def build():
    with open(os.path.join(ADDON, "blender_manifest.toml"), "rb") as f:
        manifest = tomllib.load(f)
    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, f"{manifest['id']}-{manifest['version']}.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for folder, dirs, files in os.walk(ADDON):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in files:
                if name.endswith((".pyc", ".blend1")) or name == "fragment_publish.py":
                    continue
                full = os.path.join(folder, name)
                z.write(full, os.path.relpath(full, ADDON))
        z.write(SHARED, "shared/fragment_publish.py")
    return out


if __name__ == "__main__":
    path = build()
    print(f"built {path}")
    sys.exit(0)
