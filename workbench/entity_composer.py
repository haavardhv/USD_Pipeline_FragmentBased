"""Entry point for the Explorer right-click entries (register.bat). Everything opens the workbench
(workbench.py); a second start hands its file to the window that's already open.

    entity_composer.py <file>               open a file: an entity in the composer, a front door in the
                                            assembler, anything else read-only
    entity_composer.py --new <folder>       a new entity in assets/..., sets/ or shots/...
    entity_composer.py --assemble <folder>  a fragment's front door, in <fragments folder>/<type>/<name>/
    entity_composer.py --inspect <file>     the same as opening it
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import conda_env  # noqa: F401,E402  (before PySide6 and pxr)
from workbench import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(sys.argv))
