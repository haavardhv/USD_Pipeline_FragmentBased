# ---- Houdini side of Havard::mz_fragment_rop::1.0 -------------------------------------------------
# The build script appends this to fragment_publish.py and stores both as the asset's PythonModule,
# so the asset needs nothing outside itself. Callbacks call kwargs['node'].hdaModule().<function>.
import hou

FALLBACK_TYPES = ["geo", "binding", "mtl", "nodegraph", "placement", "scatter", "lightrig", "camera", "render", "edit"]


def _registry(node):
    return find_registry(node.evalParm("project_root"))


def type_menu(node):
    reg = _registry(node)
    names = list(reg["types"]) if reg else FALLBACK_TYPES
    out = []
    for n in names:
        out += [n, n]
    return out


def request(node):
    fr = None
    if node.parm("trange").evalAsString() == "range":
        f = node.parmTuple("f").eval()
        fr = (f[0], f[1])
    purpose = node.parm("purpose").evalAsString()
    return Request(
        project_root=node.evalParm("project_root"),
        ftype=node.evalParm("type"),
        name=node.evalParm("name").strip(),
        base=node.evalParm("base").strip(),
        artist=node.evalParm("artist"),
        comment=node.evalParm("comment"),
        status=node.parm("status").evalAsString(),
        hip_file=hou.hipFile.basename(),
        rop_path=node.path(),
        frame_range=fr,
        variant_set=node.evalParm("variant_set").strip(),
        variant=node.evalParm("variant").strip(),
        purpose="" if purpose == "none" else purpose)


def _output(req):
    return [os.path.normcase(os.path.normpath(os.path.join(req.folder(), f))) for f in req.output_names()]


def problems(node, req=None):
    """[(level, message)]: the request's own checks, plus another fragment ROP writing the same file."""
    req = req or request(node)
    out = req.check(_registry(node))
    mine = set(_output(req))
    for other in node.type().instances():
        if other.path() != node.path() and not other.isBypassed():
            try:
                if mine & set(_output(request(other))):
                    out.append(("error", f"{other.path()} writes the same file. One file, one ROP."))
            except hou.Error:
                pass
    return out


def refresh(node, **_):
    """Show the file a publish would write and anything that stops it. Publish is enabled only when
    nothing does."""
    req = request(node)
    issues = problems(node, req)
    errors = [m for lvl, m in issues if lvl == "error"]
    lines = ["Writes %s/%s/%s/%s" % (req.fragments_dir(), req.type, req.name or "<name>", req.output_names()[0])]
    lines += [f"{lvl.upper()}: {m}" for lvl, m in issues]
    path = os.path.join(req.folder(), req.output_names()[0]).replace(os.sep, "/")
    exists = os.path.isfile(path)
    if not exists:
        lines.append("Not published yet: the output is empty until it is.")
    node.parm("out_file").set(path)
    node.parm("published").set(1 if exists else 0)
    node.parm("valid").set(0 if errors else 1)
    node.parm("message").set("\n".join(lines))


def reload_output(node):
    """Show the file just written: reload the sublayer that loads it."""
    load = node.node("published")
    if load is None:
        return
    p = load.parm("reload")
    try:
        if p is not None:
            p.pressButton()
        load.cook(force=True)
    except hou.Error:
        pass                                          # the output updates on its next cook


def publish(node, **_):
    req = request(node)
    errors = [m for lvl, m in problems(node, req) if lvl == "error"]
    if errors:
        _report(node, "Nothing published.\n" + "\n".join("ERROR: " + e for e in errors), error=True)
        return
    inputs = node.inputs()
    if not inputs or inputs[0] is None:
        _report(node, "Nothing published: connect the stage to publish.", error=True)
        return
    # The USD ROP writes what it is fed to a temporary name next to the final file; publish_file checks
    # it against the type's rules and only then writes it under its final name.
    os.makedirs(req.folder(), exist_ok=True)
    tmp = req.temp_output()
    node.parm("temp_out").set(tmp.replace(os.sep, "/"))      # the inner ROP reads it (and the frames)
    rop = node.node("write")
    try:
        rop.render()
        final, notes = publish_file(req, tmp)
    except (hou.Error, ValueError) as e:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        _report(node, "Nothing published. The input doesn't have the shape of a %s file:\n%s" %
                (req.type, "\n".join("- " + line for line in str(e).splitlines())), error=True)
        return
    refresh(node)
    reload_output(node)
    rel = os.path.relpath(final, req.project_root).replace(os.sep, "/")
    _report(node, "Published " + time.strftime("%Y-%m-%d %H:%M") + ": " + rel +
            ("\n" + "\n".join(notes) if notes else ""))


def open_folder(node, **_):
    folder = request(node).folder()
    if os.path.isdir(folder):
        hou.ui.showInFileBrowser(folder + os.sep)
    else:
        _report(node, f"{folder} does not exist yet: publish first.", error=True)


def _report(node, text, error=False):
    node.parm("message").set(text)
    if hou.isUIAvailable():
        hou.ui.displayMessage(text.split("\n")[0], details=text,
                              severity=hou.severityType.Error if error else hou.severityType.Message)
    else:
        print(text)
