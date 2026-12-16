"""Build Havard::mz_texture_rop::2.0 (Copernicus COP) into V:/Projects_Havard/2026/USD_RND/USD_Pipeline_FragmentBased/houdini: the texture ROP for fragments.

Run ONE of these:
  * From a terminal (Houdini 22 Indie):
        hython V:/Projects_Havard/2026/USD_RND/USD_Pipeline_FragmentBased/houdini/src/mz_texture_rop/build_mz_texture_rop.py
  * Inside Houdini: Windows > Python Shell, then
        exec(open(r"V:/Projects_Havard/2026/USD_RND/USD_Pipeline_FragmentBased/houdini/src/mz_texture_rop/build_mz_texture_rop.py").read())

2.0 starts as a copy of 1.0's definition, so the inner Copernicus network (input -> resample ->
ROP Image) is exactly 1.0's. Only the parameters, the Python module and the help change:
  - the file goes to the material's fragment: <root>/<fragments folder>/mtl/<name>/tex/
  - Name is the mtl fragment's name (mtl-...), with a menu of the existing ones
  - Sub Folder is gone: fragments are sorted by type, not by folder
1.0 is not touched, so work files on the old tree keep writing where they did.
texture_rules.py (no Houdini) and texture_rop_module.py are joined into the PythonModule.
Re-running the script updates 2.0 in place.
"""
import os

import hou

OLD = "Havard::mz_texture_rop::1.0"
NEW = "Havard::mz_texture_rop::2.0"
LABEL = "Mz Texture Rop"
REPO_DIR = "V:/Projects_Havard/2026/USD_RND/USD_Pipeline_FragmentBased/houdini"
OLD_FILE = REPO_DIR + "/cop_Havard--mz_texture_rop-1.0.hdalc"
HDA_FILE = REPO_DIR + "/cop_Havard--mz_texture_rop-2.0.hdalc"

try:
    SRC_DIR = os.path.dirname(os.path.abspath(__file__))
except NameError:  # exec() from the Python Shell
    SRC_DIR = REPO_DIR + "/src/mz_texture_rop"
MODULE_FILES = [os.path.join(SRC_DIR, "texture_rules.py"), os.path.join(SRC_DIR, "texture_rop_module.py")]

HELP = """= Mz Texture Rop =

#type: node
#context: cop
#internal: Havard::mz_texture_rop::2.0

\"\"\"Exports a material's texture into its mtl fragment.\"\"\"

Writes its input image, at the set resolution, to
`<project root>/_fragments/mtl/<name>/tex/<name>[_<descriptor>]_<type>_<resolution>.exr`.
A texture is data of the material that reads it, so it lives in that material's fragment folder.
The fragments folder's name comes from `fragment_types.json` (`fragments_folder`).

Render to Disk stays disabled until every check passes; Message lists what stops it.

@parameters

Project Root:
    The content root that holds the fragments folder, through a variable: `$PROJECT/content/<project>`.

Name:
    The mtl fragment the texture belongs to: `mtl-stone`, or `mtl-pebbles` for env-pebbles' own material.
    The menu lists the mtl fragments that exist.

Descriptor:
    Optional, one token: lowercase words joined by hyphens.

Type:
    The channel. Changing it sets Color Managed and Bit Depth to match.

Resolution:
    The square size the image is resampled to.

Colorspace, Use OCIO Default:
    The colour space base colour and emission are written in, and next to it the toggle that hands the
    choice to the OCIO config. Off (the default): pick it in the menu; it starts at ACEScg, the
    pipeline's working space, and must exist in the active config. On: the colour space the active
    config gives an EXR (its file rules, else scene_linear), shown by name in the greyed-out menu and
    looked up again whenever the scene opens. Raw channels (normal, AORMT, mask, opacity,
    displacement) are written without a colour conversion, and both are greyed out for them.
"""


def find_type(name):
    for cat in hou.nodeTypeCategories().values():
        t = cat.nodeType(name)
        if t is not None and t.definition() is not None:
            return t
    return None


def set_section(definition, name, contents):
    sections = definition.sections()
    if name in sections:
        sections[name].setContents(contents)
    else:
        definition.addSection(name, contents)


def parm_templates(old_ptg):
    ptg = old_ptg
    if ptg.find("sub_folder") is not None:
        ptg.remove("sub_folder")

    name = hou.StringParmTemplate(
        "name", "Name", 1, default_value=("",),
        item_generator_script="kwargs['node'].hdaModule().name_menu(kwargs['node'])",
        item_generator_script_language=hou.scriptLanguage.Python,
        menu_type=hou.menuType.StringReplace,
        script_callback='hou.phm().refresh(kwargs["node"])',
        script_callback_language=hou.scriptLanguage.Python)
    name.setHelp("The mtl fragment the texture belongs to, e.g. mtl-stone.")
    ptg.replace("name", name)

    out = ptg.find("output_path")
    out.setDefaultExpression(("hou.pwd().hdaModule().output_path(hou.pwd())",))
    out.setDefaultExpressionLanguage((hou.scriptLanguage.Python,))
    ptg.replace("output_path", out)

    # Colour space, on one row: the menu, then the toggle that hands it to the OCIO config.
    # Off: the menu is editable and starts at ACEScg. On: Automatic, menu greyed out. Raw channels: both greyed.
    if ptg.find("use_config_colourspace") is not None:
        ptg.remove("use_config_colourspace")
    cs = ptg.find("ociocolorspace")
    cs.setConditional(hou.parmCondType.DisableWhen, "{ use_config_colourspace == 1 } { color_managed == 0 }")
    cs.setHelp("The colour space colour channels are written in. Starts at ACEScg, the pipeline's working space.")
    cs.setDefaultValue(("ACEScg",))           # the default when colour managed; the module matches the config's spelling
    cs.setJoinWithNext(True)
    ptg.replace("ociocolorspace", cs)
    t = hou.ToggleParmTemplate("use_config_colourspace", "Use OCIO Default", default_value=False,
                               script_callback='hou.phm().on_colour_toggle(kwargs["node"])',
                               script_callback_language=hou.scriptLanguage.Python)
    t.setConditional(hou.parmCondType.DisableWhen, "{ color_managed == 0 }")
    t.setHelp("On: colour channels are written in the colour space the active OCIO config gives an EXR, and the "
              "greyed-out menu shows its name. Raw channels are written without a colour conversion either way.")
    ptg.insertAfter("ociocolorspace", t)

    # Colour Space choices go through the module, so a change re-checks and keeps the menu in step
    cs = ptg.find("ociocolorspace")
    cs.setScriptCallback('hou.phm().refresh(kwargs["node"])')
    cs.setScriptCallbackLanguage(hou.scriptLanguage.Python)
    ptg.replace("ociocolorspace", cs)

    root = ptg.find("project_root")
    root.setHelp("The content root that holds the fragments folder, through a variable: $PROJECT/content/<project>.")
    ptg.replace("project_root", root)
    return ptg


def build():
    code = "\n\n".join(open(f, encoding="utf-8").read() for f in MODULE_FILES)
    new = find_type(NEW)
    if new is None:
        old = find_type(OLD)
        if old is None:
            hou.hda.installFile(OLD_FILE)
            old = find_type(OLD)
        if old is None:
            raise RuntimeError("Can't find %s to start 2.0 from (looked in %s)." % (OLD, OLD_FILE))
        old.definition().copyToHDAFile(HDA_FILE, new_name=NEW, new_menu_name=LABEL)
        hou.hda.installFile(HDA_FILE)
        new = find_type(NEW)
    d = new.definition()
    d.setParmTemplateGroup(parm_templates(d.parmTemplateGroup()))
    set_section(d, "PythonModule", code)
    d.setExtraFileOption("PythonModule/IsPython", True)
    d.setExtraFileOption("PythonModule/IsScript", True)
    d.setExtraFileOption("PythonModule/IsExpr", False)
    # With Use OCIO Default on, the config's colour space is looked up again whenever the scene opens.
    refresh_script = 'kwargs["node"].hdaModule().refresh(kwargs["node"])\n'
    for event in ("OnCreated", "OnLoaded"):
        set_section(d, event, refresh_script)
        d.setExtraFileOption(event + "/IsPython", True)
        d.setExtraFileOption(event + "/IsScript", True)
    set_section(d, "Help", HELP)
    d.setComment("Exports a material's texture into its mtl fragment's tex/ folder.")
    loaded_from = d.libraryFilePath()
    d.save(HDA_FILE)                    # always into this repo, even when Houdini loaded it from elsewhere
    if os.path.normcase(os.path.abspath(loaded_from)) != os.path.normcase(os.path.abspath(HDA_FILE)):
        print("Note: Houdini had this asset loaded from %s. Take that folder off HOUDINI_OTLSCAN_PATH, "
              "or that copy keeps competing with this one." % loaded_from)
        try:
            hou.hda.uninstallFile(loaded_from)
        except hou.OperationFailed:
            pass
        hou.hda.installFile(HDA_FILE)
    print("Saved %s to %s" % (NEW, HDA_FILE))
    return d


build()
