# ---- Houdini side of Havard::mz_texture_rop::2.0 --------------------------------------------------
# The build script appends this to texture_rules.py and stores both as the asset's PythonModule.
# Hookups: parameter callbacks call hou.phm().refresh / on_type_changed; the hidden output_path
# parameter is the expression hou.pwd().hdaModule().output_path(hou.pwd()), which the inner
# ROP Image reads with chs("../output_path"); the Name menu calls name_menu.
import textwrap

import hou

ROP = "rop_image1"
WRAP = 52


def output_path(node):
    """The hidden output_path parameter's expression; the inner ROP Image writes here."""
    raw = lambda p: node.parm(p).evalAsString()
    return output_path_rule(node.evalParm("project_root"), raw("name"), raw("descriptor"),
                            raw("type"), raw("resolution"))


def name_menu(node):
    names = material_names(node.evalParm("project_root"))
    return [x for n in names for x in (n, n)]


def ocio_spaces():
    """The active OCIO config's colour space names."""
    try:
        return list(hou.Color.ocio_spaces())
    except Exception:
        try:
            import PyOpenColorIO as OCIO
            return list(OCIO.GetCurrentConfig().getColorSpaceNames())
        except Exception:
            return []


def config_default_space(node):
    """The colour space the active OCIO config gives this texture's EXR: its file rules for the output
    path, else its scene_linear role. None when the config can't be read; the ROP then writes Automatic."""
    try:
        import PyOpenColorIO as OCIO
        path = ""
        try:
            path = hou.Color.ocio_configPath()
        except Exception:
            path = hou.getenv("OCIO") or ""
        cfg = OCIO.Config.CreateFromFile(path) if path else OCIO.GetCurrentConfig()
        name = ""
        try:
            name = cfg.getColorSpaceFromFilepath(node.evalParm("output_path"))
        except Exception:
            name = ""
        if not name or cfg.getColorSpace(name) is None:
            cs = cfg.getColorSpace(OCIO.ROLE_SCENE_LINEAR)
            name = cs.getName() if cs is not None else ""
        return name or None
    except Exception:
        return None


def set_colour_space(node):
    """Keep the colour space parameter (which the inner ROP Image reads) in step with the toggle:
    with Use OCIO Default on, the config's colour space for this EXR, by name; off, the artist's
    choice, starting at ACEScg."""
    current = node.parm("ociocolorspace").evalAsString()
    want, _problem = colour_space_for(node.evalParm("type"), node.evalParm("use_config_colourspace"),
                                      current, ocio_spaces(), config_default_space(node))
    if want and current != want:
        node.parm("ociocolorspace").set(want)


def node_problems(node):
    raw = lambda p: node.parm(p).evalAsString()
    return problems(node.parm("project_root").unexpandedString(), node.evalParm("project_root"),
                    raw("name"), raw("descriptor"), raw("type"), raw("resolution"),
                    node.evalParm("color_managed"), raw("bit_depth"), raw("output_path"),
                    colour_space=raw("ociocolorspace"), use_config_default=node.evalParm("use_config_colourspace"),
                    names=ocio_spaces(), config_default=config_default_space(node))


def refresh(node):
    """Set the colour space, re-validate, and update the valid toggle and the message field."""
    set_colour_space(node)
    p = node_problems(node)
    text = "OK" if not p else ("\n" + "-" * WRAP + "\n").join(
        textwrap.fill(m, width=WRAP, initial_indent="- ", subsequent_indent="  ", break_on_hyphens=False)
        for m in p)
    for parm, value in (("valid", not p), ("message", text)):
        if node.parm(parm):
            node.parm(parm).set(value)
    return not p


def on_colour_toggle(node):
    """Callback on Use OCIO Default. Turning it off starts the artist's choice at ACEScg again,
    not at the config's colour space it was showing."""
    if not node.evalParm("use_config_colourspace"):
        name = pick_colour_space(ocio_spaces())
        if name:
            node.parm("ociocolorspace").set(name)
    refresh(node)


def on_type_changed(node):
    """Callback on 'type': set colour management and bit depth to match, then re-validate."""
    channel = node.evalParm("type")
    node.parm("color_managed").set(channel in COLOUR_MANAGED)
    node.parm("bit_depth").set(bit_depth_for(channel))
    refresh(node)
