"""mz_texture_rop 2.0: where a texture goes in the fragment system, and what stops an export.

No Houdini in here, so it can be tested outside Houdini. build_mz_texture_rop.py joins this file and
texture_rop_module.py into the asset's PythonModule.

A texture is data of the material that reads it, so it lives in that mtl fragment's folder:
    <project root>/<fragments folder>/mtl/<name>/tex/<name>[_<descriptor>]_<type>_<resolution>.exr
<fragments folder> comes from fragment_types.json (fragments_folder) at or above the project root.
<name> is the mtl fragment's name: mtl-stone, or mtl-pebbles for env-pebbles' own material.
The rules for descriptor, type, resolution, colour management and bit depth are 1.0's, unchanged
(vault: Texture filenames, Texture export, Filename grammar, File paths). Colour channels (bc, e) are
written in ACEScg (vault: Colour configuration), or in the OCIO config's default when the artist asks.
"""
import json
import os
import re

TOKEN = r"[a-z0-9]+(?:-[a-z0-9]+)*"
TOKEN_RE = re.compile(TOKEN)
TOKEN_HELP = "lowercase letters, digits and hyphens only; no spaces, no underscores"

# The texture belongs to a material: the mtl fragment's name, mtl-<name>
NAME = re.compile(r"mtl-%s" % TOKEN)
NAME_HELP = "mtl-<name>, the material fragment the texture belongs to, e.g. mtl-stone"

BANNED_WORDS = ("final", "latest", "new", "test", "fix")                 # Filename grammar
CHANNELS = ("bc", "n", "aormt", "m", "e", "op", "disp")                    # Texture filenames
COLOUR_MANAGED = ("bc", "e")
RESOLUTIONS = ("128", "256", "512", "1k", "2k", "4k", "8k")
FULL_FLOAT = ("disp",)                     # Texture export: half float, displacement in full float

# Colour configuration: colour channels are written in the working space, ACEScg, unless the artist
# chooses the OCIO config's own default (Automatic: the config's scene-linear space).
COLOUR_SPACE = "ACEScg"
AUTOMATIC = "Automatic"

FILENAME_RE = re.compile(
    r"(?P<name>{t})(?:_(?P<descriptor>{t}))?_(?P<channel>{c})_(?P<res>{r})"
    r"(?:\.(?:\d{{4}}|<UDIM>|%\(UDIM\)d))?\.exr".format(
        t=TOKEN, c="|".join(CHANNELS), r="|".join(RESOLUTIONS)))


def bit_depth_for(channel):
    """The bit_depth menu token a channel is exported with."""
    return "32_bit" if channel in FULL_FLOAT else "half_float"


def pick_colour_space(names, wanted=COLOUR_SPACE):
    """The active OCIO config's name for a colour space. Configs spell it differently ("ACEScg",
    "ACES - ACEScg", "acescg"), so match the name itself, then a name ending in it. None if absent."""
    w = wanted.lower()
    exact = [n for n in names if n.lower() == w]
    if exact:
        return exact[0]
    tail = [n for n in names if n.lower().replace("_", " ").split(" - ")[-1].strip() == w]
    return tail[0] if tail else None


def colour_space_for(channel, use_config_default, current, names, config_default=None):
    """(the colour space the ROP should write with, problem or None).
    Raw channels keep whatever is set: the ROP writes them without a colour conversion.
    Use OCIO Default on: the colour space the active config gives this EXR (config_default), shown and
    written by name; Automatic only when it couldn't be looked up. Off: the artist's choice, starting
    at ACEScg; it must be a colour space the active config has (names; empty when the config couldn't
    be read: not checked)."""
    if channel not in COLOUR_MANAGED:
        return current, None
    if use_config_default:
        return (config_default or AUTOMATIC), None
    if current and current != AUTOMATIC:
        if names and current not in names:
            return current, "Colour Space: '%s' is not in the active OCIO config." % current
        return current, None
    name = pick_colour_space(names)
    if name is None:
        return current or AUTOMATIC, ("Colour Space: the active OCIO config has no %s. Pick one in the menu, "
                                      "point $OCIO at the pipeline config, or turn on Use OCIO Default." % COLOUR_SPACE)
    return name, None


def banned(token):
    return [w for w in token.split("-") if w in BANNED_WORDS]


def token(value):
    """Lowercase; spaces and underscores become hyphens (an underscore never sits inside a token)."""
    return "-".join(value.strip().lower().replace("_", " ").split())


def find_registry(project_root):
    d = os.path.abspath(os.path.expandvars(project_root or "."))
    while True:
        f = os.path.join(d, "fragment_types.json")
        if os.path.exists(f):
            with open(f, encoding="utf-8") as fh:
                return json.load(fh)
        if os.path.dirname(d) == d:
            return None
        d = os.path.dirname(d)


def fragments_dir(project_root):
    reg = find_registry(project_root)
    return (reg or {}).get("fragments_folder", "fragments")


def output_path_rule(root, name, descriptor, channel, resolution):
    """The file this export writes. root is the expanded project root."""
    root = root.replace("\\", "/").rstrip("/")
    name = token(name)
    parts = [name, token(descriptor), token(channel), token(resolution)]
    filename = "_".join(p for p in parts if p) + ".exr"
    return "/".join(p for p in (root, fragments_dir(root), "mtl", name, "tex", filename) if p)


def problems(root_raw, root, name, descriptor, channel, resolution, color_managed, bit_depth, out_path,
             colour_space=None, use_config_default=False, names=(), config_default=None):
    """Every reason not to export, as a list of messages. root_raw is Project Root as typed.
    colour_space is the ROP's colour space parameter; names are the active OCIO config's spaces."""
    out = []
    root_raw = (root_raw or "").strip()
    if not root_raw:
        out.append("Project Root is empty")
    elif not root_raw.startswith("$"):
        out.append("Project Root: use $PROJECT, not an absolute path")
    elif find_registry(root) is None:
        out.append("Project Root: no fragment_types.json in %s or above it. Is $PROJECT the fragments project tree?" % root)

    if not name.strip():
        out.append("Name is empty")
    elif not NAME.fullmatch(name):
        out.append("Name: expected %s" % NAME_HELP)
    elif banned(name):
        out.append("Name: '%s' is not allowed in a name" % banned(name)[0])

    if descriptor:
        if not TOKEN_RE.fullmatch(descriptor):
            out.append("Descriptor: %s" % TOKEN_HELP)
        elif descriptor in CHANNELS or descriptor in RESOLUTIONS:
            out.append("Descriptor: '%s' is a channel or resolution token" % descriptor)
        elif banned(descriptor):
            out.append("Descriptor: '%s' is not allowed in a name" % banned(descriptor)[0])

    channel = channel.strip()
    if channel not in CHANNELS:
        out.append("Type: expected one of %s" % ", ".join(CHANNELS))
    else:
        if bool(color_managed) != (channel in COLOUR_MANAGED):
            out.append("Color Managed: should be %s for '%s'" % ("on" if channel in COLOUR_MANAGED else "off", channel))
        if bit_depth != bit_depth_for(channel):
            out.append("Bit Depth: should be %s for '%s'" % (bit_depth_for(channel), channel))
        if colour_space is not None:
            want, problem = colour_space_for(channel, use_config_default, colour_space, names, config_default)
            if problem:
                out.append(problem)
            elif colour_space != want:
                out.append("Colour Space: should be %s for '%s'" % (want, channel))

    if resolution.strip() not in RESOLUTIONS:
        out.append("Resolution: expected one of %s" % ", ".join(RESOLUTIONS))

    if not out:                              # only once the fields are clean, so errors aren't doubled
        folder, filename = os.path.split(out_path.replace("\\", "/"))
        if not FILENAME_RE.fullmatch(filename):
            out.append("Output Path: '%s' doesn't follow Texture filenames" % filename)
        elif not folder.endswith("/%s/mtl/%s/tex" % (fragments_dir(root), name)):
            out.append("Output Path: must be in %s/mtl/<name>/tex/" % fragments_dir(root))
    return out


def material_names(root):
    """The mtl fragments that exist, for the Name menu."""
    base = os.path.join(root, fragments_dir(root), "mtl")
    if not os.path.isdir(base):
        return []
    return sorted((d for d in os.listdir(base) if not d.startswith(".") and os.path.isdir(os.path.join(base, d))),
                  key=str.lower)
