"""Build Havard::mz_fragment_rop::1.0 (LOP) into V:/Projects_Havard/2026/USD_RND/USD_Pipeline_FragmentBased/houdini.

Run ONE of these:
  * From a terminal (Houdini 22 Indie):
        hython V:/Projects_Havard/2026/USD_RND/USD_Pipeline_FragmentBased/houdini/src/mz_fragment_rop/build_mz_fragment_rop.py
  * Inside Houdini: Windows > Python Shell, then
        exec(open(r"V:/Projects_Havard/2026/USD_RND/USD_Pipeline_FragmentBased/houdini/src/mz_fragment_rop/build_mz_fragment_rop.py").read())

fragment_publish.py (the publish rules, no Houdini in it) and fragment_rop_module.py (the buttons)
are joined and embedded as the asset's PythonModule, so the finished .hdalc has no outside
dependencies. Re-running the script updates the asset in place. mz_usd_rop is not touched.
"""
import os

import hou

ASSET_NAME = "Havard::mz_fragment_rop::1.0"
ASSET_LABEL = "Mz Fragment ROP"
TAB_SUBMENU = "Mz_Resources/Export"
REPO_DIR = "V:/Projects_Havard/2026/USD_RND/USD_Pipeline_FragmentBased/houdini"
HDA_FILE = REPO_DIR + "/lop_Havard--mz_fragment_rop-1.0.hdalc"

try:
    SRC_DIR = os.path.dirname(os.path.abspath(__file__))
except NameError:  # exec() from the Python Shell
    SRC_DIR = REPO_DIR + "/src/mz_fragment_rop"
MODULE_FILES = [os.path.join(SRC_DIR, "fragment_publish.py"), os.path.join(SRC_DIR, "fragment_rop_module.py")]

HELP = """= Mz Fragment ROP =

#type: node
#context: lop
#internal: Havard::mz_fragment_rop::1.0
#icon: LOP/usd_rop

\"\"\"Publishes the input stage as the data files of one fragment.\"\"\"

Writes into `<fragments folder>/<type>/<name>/` under the project root (`_fragments`, named in `fragment_types.json`). It never writes entity files
or front doors: use Compose entity and Assemble fragment (right-click menu) for those.

The ROP exports what it is fed, and checks it. Nothing is cut, renamed or re-rooted: author the data
the way the type says, and the ROP refuses anything else with the reason in Message. One ROP writes
exactly one file. The rules per type are in `fragment_types.json` ("file"):
- __geo__: `<name>_geo_<variant or default>[_<purpose>].usdc`. One root prim, `/Root`, with no type
  and carrying nothing, with the meshes below. No variants, no kind, no transform on the root. Variant,
  Variant Set and Purpose name the file and go in its metadata. Give each variant and purpose its own
  ROP, fed only that data. Assemble fragment puts the files together in the front door.
- __binding__: the asset's look. `/Root` (def or over, untyped) with `material:binding` relationships to slots
  `/Root/Mtl/<Slot>`, and each slot filled by a reference to an mtl fragment. That reference is the
  only composition allowed. Every bound slot must be filled and every filled slot bound. Put the
  geometry above the Layer Break, and the material references and assignments below it.
  One look: leave Variant Set and Variant empty, and it writes `<name>_binding.usda`. Several looks:
  Variant Set `lookVariant`, Variant the look's name, one ROP per look, each fed one complete look.
  It writes `<name>_binding_<look>.usda`, and Assemble fragment writes the front door that selects one.
- __mtl__: `/Root`, a Material.
- __nodegraph__: one NodeGraph, any name.
- __placement__: one layer of dressing under `/Root`, untyped and carrying nothing; every prim it places
  sets its full transform, ops and `xformOpOrder`. The composer references it onto
  `/World/Environment/<Name>` (a set) or `/World/Props/<Name>` (a shot).
- __scatter__: like geo, `<name>_scatter_<variant or default>[_<purpose>].usdc`: `/Root`, untyped and carrying
  nothing, with one PointInstancer below it whose prototypes reference entities. Assemble fragment
  writes the front door that payloads it, with its bounds.
- __lightrig__: `/Root`, untyped and carrying nothing, with the rig's lights below it, referenced onto
  `/World/Lighting/<Name>`. Alternatives (day, night): Variant Set `lightVariant`, one ROP per rig.
- __camera__: `/Root`, the Camera itself, referenced onto `/World/Cameras/Main` in a shot, its one camera.
- __render__: `/Render/<Name>`, one RenderSettings named after the fragment, with its products and vars below
  it, at absolute paths: nothing outside `/Render`. Sublayered into a set or shot, so it can name the
  shot's camera, `/World/Cameras/Main`. One fragment per way of rendering: render-animatic, render-final.
- __edit__: overrides of what a set or shot holds, with absolute paths and written against __Base__,
  the entity it edits: overs only, never defs. Every over must land on a prim the base has, and not
  inside an instance. A prune is an edit that only deactivates or hides.

Author referenced fragments under `/Root`; in the work file, reference that branch onto where it lands
to work in context. Lights can't link to geometry outside their rig: a reference can't reach out.

Every file: no sublayers (use a Layer Break), no variant sets and no kind on the root. The ROP adds
only the provenance tags in the layer metadata, and the default prim when there is one root.

The output is the file this ROP publishes, loaded on its own, so you can see that it exported correctly. Before the first publish the output is an empty stage. Nodes that need the whole asset (a lookdev on all variants, for example) take the ROP's input instead.

@parameters

Project Root:
    The content root that holds the fragments folder (`_fragments`). `fragment_types.json` is found at or above it.

Type:
    The fragment type, from `fragment_types.json`.

Name:
    Lowercase words joined by hyphens, like `env-column` or `test-0010-cam-a`.

Variant Set, Variant, Purpose:
    Geo and scatter (all three), looks and light rigs (Variant only, in `lookVariant` / `lightVariant`).
    They name the file and go in its metadata. They never change the data.

Base:
    Edit only: the entity file the edits are written against, like `sets/set-alhambra.usda`. Every
    over must land on a prim it has.

Status:
    A fragment whose files are __locked__ is not published over.

Publish:
    Writes the input and checks it against the type's rules; only a file that fits replaces the
    published one. Disabled until the fields are valid; Message lists what stops it, including another
    fragment ROP in the scene that writes the same file, and after a refused publish, what in the
    input doesn't fit.
"""

TOOLS_SHELF = """<?xml version="1.0" encoding="UTF-8"?>
<shelfDocument>
  <tool name="$HDA_DEFAULT_TOOL" label="$HDA_LABEL" icon="$HDA_ICON">
    <toolMenuContext name="viewer">
      <contextNetType>LOP</contextNetType>
    </toolMenuContext>
    <toolMenuContext name="network">
      <contextOpType>$HDA_TABLE_AND_NAME</contextOpType>
    </toolMenuContext>
    <toolSubmenu>%s</toolSubmenu>
    <script scriptType="python"><![CDATA[import loptoolutils

loptoolutils.genericTool(kwargs, '$HDA_NAME')]]></script>
  </tool>
</shelfDocument>
""" % TAB_SUBMENU

CB = "kwargs['node'].hdaModule().refresh(kwargs['node'])"


def _cb(t, code=CB):
    t.setScriptCallback(code)
    t.setScriptCallbackLanguage(hou.scriptLanguage.Python)
    return t


def parm_templates():
    ptg = hou.ParmTemplateGroup()
    ptg.append(_cb(hou.StringParmTemplate(
        "project_root", "Project Root", 1, default_value=("$PROJECT",),
        string_type=hou.stringParmType.FileReference, file_type=hou.fileType.Directory)))
    ptg.append(hou.SeparatorParmTemplate("sep0"))

    # A one-line Python menu script is evaluated as an expression: no 'return'.
    t = hou.StringParmTemplate("type", "Type", 1, default_value=("geo",),
                               item_generator_script="kwargs['node'].hdaModule().type_menu(kwargs['node'])",
                               item_generator_script_language=hou.scriptLanguage.Python,
                               menu_type=hou.menuType.Normal)
    ptg.append(_cb(t))
    ptg.append(_cb(hou.StringParmTemplate("name", "Name", 1, default_value=("",))))

    vs = hou.StringParmTemplate("variant_set", "Variant Set", 1, default_value=("",))
    vs.setConditional(hou.parmCondType.HideWhen, "{ type != geo type != binding type != scatter type != lightrig }")
    vs.setHelp("geo, scatter: empty when there are no variants, else its variant set, like model. "
               "binding: empty for an asset with one look, else lookVariant. lightrig: empty for one rig, "
               "else lightVariant.")
    ptg.append(_cb(vs))
    v = hou.StringParmTemplate("variant", "Variant", 1, default_value=("",))
    v.setConditional(hou.parmCondType.HideWhen, "{ type != geo type != binding type != scatter type != lightrig }")
    v.setHelp("The variant this file holds. geo: empty means no variant, and the file name says default. "
              "binding: the look, like clean or mossy; empty means the asset has one look.")
    ptg.append(_cb(v))
    p = hou.MenuParmTemplate("purpose", "Purpose", ("none", "render", "proxy"), ("None", "Render", "Proxy"),
                             default_value=0)
    p.setConditional(hou.parmCondType.HideWhen, "{ type != geo type != scatter }")
    ptg.append(_cb(p))

    b = hou.StringParmTemplate("base", "Base", 1, default_value=("",))
    b.setConditional(hou.parmCondType.HideWhen, "{ type != edit }")
    b.setHelp("The entity this edit changes, from the project root: shots/test/test-0010.usda. Every over "
              "is checked against it.")
    ptg.append(_cb(b))

    ptg.append(hou.SeparatorParmTemplate("sep1"))
    tr = hou.MenuParmTemplate("trange", "Frames", ("current", "range", "stage"),
                              ("Current Frame", "Frame Range", "Frame Range From Stage"), default_value=0)
    tr.setHelp("Current Frame writes one frame. Frame Range writes Start/End. Frame Range From Stage writes the "
               "input stage's own start and end time codes, as set by a Configure Layer: one ROP per shot camera, "
               "each with its own range.")
    ptg.append(tr)
    f = hou.FloatParmTemplate("f", "Start/End", 2, default_value=(1, 240),
                              default_expression=("$FSTART", "$FEND"),
                              default_expression_language=(hou.scriptLanguage.Hscript,) * 2)
    f.setConditional(hou.parmCondType.HideWhen, "{ trange == current } { trange == stage }")
    ptg.append(f)

    ptg.append(hou.SeparatorParmTemplate("sep2"))
    ptg.append(hou.StringParmTemplate("artist", "Artist", 1, default_value=("$USER",)))
    ptg.append(hou.StringParmTemplate("comment", "Comment", 1, default_value=("",)))
    ptg.append(_cb(hou.MenuParmTemplate("status", "Status", ("placeholder", "production_ready", "locked"),
                                        ("Placeholder", "Production Ready", "Locked"), default_value=0)))

    ptg.append(hou.SeparatorParmTemplate("sep3"))
    valid = hou.ToggleParmTemplate("valid", "Valid", default_value=False)
    valid.hide(True)
    ptg.append(valid)
    pub = hou.ButtonParmTemplate("publish", "Publish")
    pub.setConditional(hou.parmCondType.DisableWhen, "{ valid == 0 }")
    ptg.append(_cb(pub, "kwargs['node'].hdaModule().publish(kwargs['node'])"))
    ptg.append(_cb(hou.ButtonParmTemplate("open_folder", "Open Folder"),
                   "kwargs['node'].hdaModule().open_folder(kwargs['node'])"))
    # Read-only, like mz_usd_rop's: a label shown as a block; the module sets its text.
    # Set by the module: the file this ROP writes, and whether it exists. The output shows that file.
    temp_out = hou.StringParmTemplate("temp_out", "Temporary Output", 1, default_value=("",))
    temp_out.hide(True)
    ptg.append(temp_out)
    out_file = hou.StringParmTemplate("out_file", "Output File", 1, default_value=("",))
    out_file.hide(True)
    ptg.append(out_file)
    published = hou.ToggleParmTemplate("published", "Published", default_value=False)
    published.hide(True)
    ptg.append(published)
    m = hou.LabelParmTemplate("message", "Message", column_labels=("",))
    m.setTags({"sidefx::look": "block"})
    ptg.append(m)
    return ptg


def set_section(definition, name, contents):
    sections = definition.sections()
    if name in sections:
        sections[name].setContents(contents)
    else:
        definition.addSection(name, contents)


def build_network(parent):
    """input -> usd_rop 'write', which Publish renders. The output is not the input stage: it is the
    file this ROP publishes, sublayered on its own, so you see exactly what was written. Until the file
    exists, the output is an empty stage. Like mz_usd_rop's output, which reloads its file."""
    for child in parent.children():
        child.destroy()
    src = parent.indirectInputs()[0]
    rop = parent.createNode("usd_rop", "write")
    rop.setInput(0, src)
    # Nodes inside a locked asset can't be changed from a callback, so the inner ROP reads its output
    # path and frames from the asset's own (hidden) parameters, which the Publish button sets.
    rop.parm("lopoutput").set('`chs("../temp_out")`')
    # Ours: 0 current, 1 range, 2 stage. The USD ROP's: 0 current, 1 range, 2 range (strict), 3 from stage.
    rop.parm("trange").setExpression('if(ch("../trange") == 2, 3, ch("../trange"))', hou.exprLanguage.Hscript)
    rop.parm("f1").setExpression('ch("../f1")', hou.exprLanguage.Hscript)
    rop.parm("f2").setExpression('ch("../f2")', hou.exprLanguage.Hscript)
    rop.parm("f3").set(1)
    # Anonymous layers are flattened into the one output file; layers loaded from disk stay arcs.
    style = rop.parm("savestyle")
    if style is not None:
        items = style.menuItems()
        pick = [i for i in items if "implicit" in i.lower()]
        if pick:
            style.set(pick[0])
        else:
            print("mz_fragment_rop: savestyle options are %s; left at default" % (items,))

    empty = parent.createNode("null", "not_published")          # no input: an empty stage
    load = parent.createNode("sublayer", "published")           # no input: only the file
    if load.parm("num_files") is not None:
        load.parm("num_files").set(1)
    fp = load.parm("filepath1")
    if fp is None:
        raise RuntimeError("The Sublayer LOP has no filepath1 parameter. Its file parameters are: %s" %
                           [p.name() for p in load.parms() if "file" in p.name()])
    fp.set('`chs("../out_file")`')
    sw = parent.createNode("switch", "published_or_empty")
    sw.setInput(0, empty)
    sw.setInput(1, load)
    sw.parm("input").setExpression('ch("../published")', hou.exprLanguage.Hscript)
    out = parent.createNode("output", "output0")
    out.setInput(0, sw)
    out.setDisplayFlag(True)
    parent.layoutChildren()


# A new node looks like Houdini's own USD ROP: the same shape and colour, read from that node type.
ON_CREATED = """node = kwargs['node']
usd_rop = hou.lopNodeTypeCategory().nodeType('usd_rop')
if usd_rop is not None:
    try:
        node.setUserData('nodeshape', usd_rop.defaultShape())
        node.setColor(usd_rop.defaultColor())
    except (AttributeError, hou.OperationFailed):
        pass
node.hdaModule().refresh(node)
"""


def build():
    code = "\n\n".join(open(f, encoding="utf-8").read() for f in MODULE_FILES)

    stage = hou.node("/stage")
    leftover = stage.node("mz_fragment_rop_build")
    if leftover is not None:
        leftover.destroy()
    work = stage.createNode("subnet", "mz_fragment_rop_build")
    try:
        existing = hou.nodeType(hou.lopNodeTypeCategory(), ASSET_NAME)
        if existing is not None and existing.definition() is not None:
            asset = work.createNode(ASSET_NAME, "mz_fragment_rop")
            asset.allowEditingOfContents()
            build_network(asset)
            definition = asset.type().definition()
            definition.updateFromNode(asset)
        else:
            sub = work.createNode("subnet", "mz_fragment_rop")
            build_network(sub)
            asset = sub.createDigitalAsset(
                name=ASSET_NAME, hda_file_name=HDA_FILE, description=ASSET_LABEL,
                min_num_inputs=1, max_num_inputs=1)
            definition = asset.type().definition()

        definition.setParmTemplateGroup(parm_templates())
        definition.setIcon("LOP_usd_rop")
        set_section(definition, "PythonModule", code)
        definition.setExtraFileOption("PythonModule/IsPython", True)
        definition.setExtraFileOption("PythonModule/IsScript", True)
        definition.setExtraFileOption("PythonModule/IsExpr", False)
        on_created = ON_CREATED
        set_section(definition, "OnCreated", on_created)
        definition.setExtraFileOption("OnCreated/IsPython", True)
        definition.setExtraFileOption("OnCreated/IsScript", True)
        set_section(definition, "Help", HELP)
        set_section(definition, "Tools.shelf", TOOLS_SHELF)
        set_section(definition, "DescriptiveParmName", "name")
        definition.setComment("Publishes the input stage as the data files of one fragment.")
        loaded_from = definition.libraryFilePath()
        definition.save(HDA_FILE)        # always into this repo, even when Houdini loaded it from elsewhere
        asset.matchCurrentDefinition()
        saved_to = HDA_FILE
    finally:
        work.destroy()

    if os.path.normcase(os.path.abspath(loaded_from)) != os.path.normcase(os.path.abspath(HDA_FILE)):
        print("Note: Houdini had this asset loaded from %s. Take that folder off HOUDINI_OTLSCAN_PATH, "
              "or that copy keeps competing with this one." % loaded_from)
        try:
            hou.hda.uninstallFile(loaded_from)
        except hou.OperationFailed:
            pass
    hou.hda.installFile(saved_to)
    print("Saved %s to %s" % (ASSET_NAME, saved_to))
    return definition


build()
