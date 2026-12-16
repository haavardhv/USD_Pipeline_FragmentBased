"""fragment_publish.py, the checks and tags mz_fragment_rop runs. There is one copy, in
houdini/src/mz_fragment_rop/. The build puts it here, in the add-on; run from the source tree, it's read from there."""
import importlib.util
import os
import sys

try:
    from . import fragment_publish  # noqa: F401  (the built add-on)
except ImportError:
    _src = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "houdini", "src",
                                         "mz_fragment_rop", "fragment_publish.py"))
    if not os.path.exists(_src):
        raise ImportError(f"fragment_publish.py is neither in the add-on nor at {_src}: build the add-on "
                          "with build_mz_fragment_export.py.")
    _spec = importlib.util.spec_from_file_location(__name__ + ".fragment_publish", _src)
    fragment_publish = importlib.util.module_from_spec(_spec)
    sys.modules[_spec.name] = fragment_publish
    _spec.loader.exec_module(fragment_publish)
