"""Regression tests for the workbench, run against a real project tree.

    python workbench/tests/run_tests.py S:/2026/Alhambra

The project folder is the one holding fragment_types.json, with its content under content/<name>/. Its USD
files and the registry are copied to a temporary folder first: the project itself is only read. Textures
aren't copied, so materials look for them in vain; nothing here needs them.

Runs offscreen (no window). Needs the workbench's Python (setup.bat or setup_viewport.bat), and
fast-simplification for the proxy tests. Exits 1 if any check fails. Settings the tests touch are put back.
"""
import glob
import os
import shutil
import sys
import tempfile
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
WORKBENCH = os.path.dirname(HERE)
REPO = os.path.dirname(WORKBENCH)
sys.path.insert(0, WORKBENCH)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MZ_FRAGMENT_ROP_SRC", os.path.join(REPO, "houdini", "src", "mz_fragment_rop"))

RESULTS = []                     # (section, name, ok, detail)
SECTION = [""]
ERRORS = []                      # exceptions raised inside Qt slots, which Qt would only print


def section(name):
    SECTION[0] = name
    print(f"\n{name}")


def check(name, ok, detail=""):
    RESULTS.append((SECTION[0], name, bool(ok), detail))
    print(f"  {'ok  ' if ok else 'FAIL'} {name}" + (f"  ({detail})" if detail and not ok else ""))
    return ok


def fixture(project):
    """A copy of the project's USD files and registry. Returns (temp root, [content roots])."""
    project = os.path.abspath(project)
    reg = os.path.join(project, "fragment_types.json")
    if not os.path.isfile(reg):
        sys.exit(f"{project} has no fragment_types.json: give the project folder, the one above content/.")
    tmp = tempfile.mkdtemp(prefix="mz-workbench-tests-")
    root = os.path.join(tmp, os.path.basename(project.rstrip("/\\")) or "project")
    os.makedirs(root)
    shutil.copy2(reg, os.path.join(root, "fragment_types.json"))
    for pf in glob.glob(os.path.join(project, "*.mzproject")):        # the project file, if it has one
        shutil.copy2(pf, os.path.join(root, os.path.basename(pf)))
    for src in glob.glob(os.path.join(project, "content", "**", "*.usd*"), recursive=True):
        if os.path.basename(src).startswith(".entity-composer-preview"):
            continue
        dst = os.path.join(root, os.path.relpath(src, project))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
    contents = sorted(d for d in glob.glob(os.path.join(root, "content", "*")) if os.path.isdir(d))
    if not contents:
        sys.exit(f"{project} has nothing under content/.")
    return tmp, contents


def snapshot(root):
    """Every file under root with its size and time, previews left out: what a viewer must not change."""
    out = {}
    for p in glob.glob(os.path.join(root, "**", "*"), recursive=True):
        if os.path.isfile(p) and not os.path.basename(p).startswith(".entity-composer-preview"):
            st = os.stat(p)
            out[p] = (st.st_size, st.st_mtime_ns)
    return out


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    tmp, contents = fixture(sys.argv[1])
    C = contents[0]
    print(f"Fixture: {C}")

    from PySide6.QtCore import QPoint, QSettings, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QDialog, QMessageBox
    app = QApplication([])
    sys.excepthook = lambda *exc: ERRORS.append("".join(traceback.format_exception(*exc)))
    settings = QSettings("Myreze", "Workbench")
    saved = {k: settings.value(k) for k in ("tabs", "scene/hidden_columns", "scene/legend")}
    QMessageBox.warning = staticmethod(lambda *a, **k: None)
    QMessageBox.information = staticmethod(lambda *a, **k: None)
    QMessageBox.exec = lambda self: 0

    from pxr import Sdf, Usd, UsdGeom
    import proxy
    import sceneview as SV
    import stage as S
    import workbench

    def pump(t=0.3):
        end = time.time() + t
        while time.time() < end:
            app.processEvents()

    settings.setValue("tabs", False)
    try:
        w = workbench.Workbench()
        w.resize(1500, 900)
        w.show()
        pump()
        st, sc = w.stage, w.stage.scene
        assets = sorted(glob.glob(os.path.join(C, "assets", "**", "*.usda"), recursive=True))
        sets = sorted(glob.glob(os.path.join(C, "sets", "**", "*.usda"), recursive=True))
        renders = sorted(glob.glob(os.path.join(C, "_fragments", "geo", "*", "*_render.usdc")))

        section("Defaults")
        check("a file first opens in Scene", st.preferred == S.SCENE, S.NAMES[st.preferred])

        # ------------------------------------------------------------------ every file, every view
        section("Every file opens in every view")
        files = sorted(glob.glob(os.path.join(C, "**", "*.usd*"), recursive=True))
        before = len(ERRORS)
        for f in files:
            w.open(f)
            app.processEvents()
            for v in (S.EDIT, S.GRAPH, S.SCENE, S.SOURCE):
                st.set_view(v)
                app.processEvents()
        check(f"{len(files)} files, no exceptions", len(ERRORS) == before,
              ERRORS[before].splitlines()[-1] if len(ERRORS) > before else "")

        # ------------------------------------------------------------------ views and navigation
        section("Views and navigation")
        if assets and sets:
            w.open(assets[0]); pump()
            frag_rows = [it for it in w.browser.items.values()
                         if it.data(0, w.browser.KIND) in ("fragfolder", "singlefolder")]
            check("fragment rows carry no status dot", bool(frag_rows) and all(it.icon(1).isNull() for it in frag_rows),
                  f"{len(frag_rows)} rows")
            st.set_view(S.SCENE); pump(0.6)
            w.open(sets[0]); pump()
            check("opening another file keeps the Scene view", st.view_index == S.SCENE, S.NAMES[st.view_index])
            check("a set has no variants panel", not st.variants.isVisibleTo(st))
            with_variants = None
            for a in assets:
                w.open(a); pump()
                if st.variants.rows:
                    with_variants = a
                    break
            if check("an asset offers its variant sets", with_variants is not None):
                r = st.variants.rows[0]
                st.set_variant(r[0], r[2], r[3][-1]); pump()
                check("choosing a variant marks it changed", any(x[5] for x in st.variants.rows))
                st.reset_variants(); pump()
                check("Reset clears the choice", not any(x[5] for x in st.variants.rows))
            for ftype in ("placement", "scatter"):
                frag = sorted(glob.glob(os.path.join(C, "_fragments", ftype, "*", f"*_{ftype}.usd*")))
                if frag:
                    w.open(frag[0]); pump()
                    check(f"a {ftype} fragment has no variants panel", not st.explores_variants() and
                          not st.variants.isVisibleTo(st))
            geo = sorted(glob.glob(os.path.join(C, "_fragments", "geo", "*", "*_geo.usd*")))
            if geo:
                w.open(geo[0]); pump()
                check("a geo fragment explores its variants", st.explores_variants())
            w.open(sets[0]); pump()
            st.set_view(S.EDIT); pump()
            if renders:
                w.open(renders[0]); pump()                  # read-only: no Compose, so Scene
                w.open(sets[0]); pump()
                check("after a read-only file, the next file stays in Scene", st.view_index == S.SCENE,
                      S.NAMES[st.view_index])
            w.open(sets[0]); pump()
            title = w.current_doc().title
            w.go_back(); pump()
            check("Back goes to the previous file", w.current_doc().title != title)
            w.go_forward(); pump()
            check("Forward returns", w.current_doc().title == title)
            editable = None
            for a in assets:
                w.open(a); pump()
                st.set_view(S.EDIT); pump()
                ed = w.current_doc()
                if hasattr(ed, "table") and ed.table.rowCount() >= 2:
                    editable = ed
                    break
            if check("an asset with two fragments to reorder", editable is not None):
                editable.table.selectRow(1); editable.move(-1); pump(0.5)
                QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Cancel)
                w.open(sets[0]); pump()
                check("Cancel keeps the unsaved entity open", w.current_doc() is editable and editable.dirty)
                QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Discard)
                w.open(sets[0]); pump()
                check("Discard opens the next file", w.current_doc() is not editable)

        # ------------------------------------------------------------------ scene tree
        section("Scene tree")
        if sets:
            w.open(sets[0]); pump(); st.set_view(S.SCENE); pump(1)
            stage = st.stage
            check("compact rows", sc.tree.sizeHintForRow(0) <= SV.SCENE_ROW_H + 2, sc.tree.sizeHintForRow(0))
            check("the tree is right of the viewport", st.scene_page.indexOf(st.view_holder) == 0)
            sc._show_column(SV.TYPE_COL, False)
            check("a hidden column is remembered", "Primitive Type" in (settings.value("scene/hidden_columns") or []))
            sc._show_column(SV.TYPE_COL, True)
            sc.legend_btn.setChecked(True); pump()
            check("Legend shows what the colours mean", sc.legend.isVisibleTo(sc) and
                  sc.legend.layout().count() == len(SV.LEGEND))
            sc.legend_btn.setChecked(False); pump()
            check("and hides again, remembered", not sc.legend.isVisibleTo(sc) and
                  settings.value("scene/legend") in (False, "false"))

            def drawn():
                return {str(p.GetPath()) for p in st.stage.Traverse()
                        if p.IsA(UsdGeom.Gprim) and UsdGeom.Imageable(p).ComputeVisibility() != UsdGeom.Tokens.invisible}

            def lights():
                return {str(p.GetPath()) for p in st.stage.Traverse() if p.HasAPI(__import__("pxr").UsdLux.LightAPI)
                        and UsdGeom.Imageable(p).ComputeVisibility() != UsdGeom.Tokens.invisible}

            def click(path, col):
                it = sc.items[path]
                sc.tree.scrollToItem(it); pump(0.1)
                y = sc.tree.visualItemRect(it).center().y()
                x = sc.tree.header().sectionViewportPosition(col) + 11
                QTest.mouseClick(sc.tree.viewport(), Qt.LeftButton, pos=QPoint(x, y))
                pump(0.5)

            sc.expand_all(); pump()
            rows = len(sc.items)
            everything, all_lights = drawn(), lights()
            branches = [p for p, it in sc.items.items() if it.childCount() and it.data(SV.STAR_COL, SV.PATH)
                        and any(d.startswith(p + "/") for d in everything)]
            # two sibling branches that each hold drawn geometry, under the same parent
            pair = next(((a, b) for a in branches for b in branches if a < b and
                         a.rsplit("/", 1)[0] == b.rsplit("/", 1)[0]), None)
            disk = snapshot(os.path.dirname(C))
            if check("two sibling branches with geometry to isolate", pair is not None):
                a, b = pair
                current = sc.current_path()
                click(a, SV.STAR_COL)
                d = drawn()
                check("one star: only its branch draws", d and all(p.startswith(a + "/") for p in d))
                check("a click on a star doesn't pick the row", sc.current_path() == current)
                check("lights stay on while isolating", lights() == all_lights)
                click(b, SV.STAR_COL)
                d = drawn()
                check("two stars: both branches draw", d and all(p.startswith((a + "/", b + "/")) for p in d)
                      and any(p.startswith(a + "/") for p in d) and any(p.startswith(b + "/") for p in d))
                click(a, SV.ACTIVE_COL)
                check("off hides a starred branch", not any(p.startswith(a + "/") for p in drawn()))
                check("the tree keeps every row", len(sc.items) == rows and sc.items[a].childCount() > 0)
                sb = sc.tree.verticalScrollBar()
                v0 = sb.value()
                st.toggle_view(sc.stars, b); pump(0.5)
                check("toggling keeps the scroll", sb.value() == v0)
                st.toggle_view(sc.stars, b); pump(0.5)
                sc.payloads.setChecked(False); pump(0.8); sc.payloads.setChecked(True); pump(0.8)
                check("the state survives a reload", sc.off == {a} and sc.stars == {a, b})
                if assets:
                    w.open(assets[0]); pump(0.8)
                    check("another file starts clean", not sc.off and not sc.stars)
                    w.open(sets[0]); pump(1)
                    check("coming back restores it", sc.off == {a} and sc.stars == {a, b})
                sc.tree.header().sectionClicked.emit(SV.STAR_COL); pump(0.6)
                check("the star header clears every star, off stays", not sc.stars and sc.off == {a})
                sc.tree.header().sectionClicked.emit(SV.ACTIVE_COL); pump(0.6)
                check("the power header turns everything back on", not sc.off and drawn() == everything)
                check("no file was written", snapshot(os.path.dirname(C)) == disk)

        # ------------------------------------------------------------------ proxies
        section("Create proxy")
        try:
            proxy.decimator()
            have = True
        except ImportError as ex:
            have = False
            check("fast-simplification is installed", False, str(ex).splitlines()[0])
        if have and renders:
            project = w.browser.project or type("P", (), {"root": C})()

            def bounds(path):
                s = Usd.Stage.Open(Sdf.Layer.OpenAsAnonymous(path))     # from disk, as published
                return UsdGeom.BBoxCache(Usd.TimeCode.EarliestTime(), ["default", "render", "proxy"]) \
                    .ComputeWorldBound(s.GetPseudoRoot()).ComputeAlignedRange()

            def close(r1, r2, tol=0.02):
                size = max((r1.GetMax() - r1.GetMin()).GetLength(), 1e-6)
                return ((r1.GetMin() - r2.GetMin()).GetLength() + (r1.GetMax() - r2.GetMax()).GetLength()) / size < tol

            def has_instancer(path):
                s = Usd.Stage.Open(path)                 # held: a stage freed mid-traverse expires its prims
                return any(p.IsA(UsdGeom.PointInstancer) for p in s.Traverse())

            instanced = [r for r in renders if has_instancer(r)]
            plain = [r for r in renders if r not in instanced]
            for r in plain + instanced:                       # every render file, both modes
                name = os.path.basename(r)
                for merge in (True, False):
                    held = Sdf.Layer.Find(r.replace("_render.", "_proxy."))
                    out, report = proxy.create(project, r, 0.1, merge, False)
                    mode = "one mesh" if merge else "hierarchy"
                    L = Sdf.Layer.OpenAsAnonymous(out)          # read from disk, not the open layer
                    if held is not None:
                        check(f"{name}, {mode}: an open proxy layer shows the new file",
                              held.ExportToString() == L.ExportToString())
                    root = L.GetPrimAtPath("/Root")
                    check(f"{name}, {mode}: written as the proxy", out.endswith("_proxy.usdc") and
                          dict(L.customLayerData).get("purpose") == "proxy")
                    check(f"{name}, {mode}: /Root untyped", root is not None and not root.typeName)
                    check(f"{name}, {mode}: bounds match the render file", close(bounds(out), bounds(r)),
                          f"{bounds(out)} vs {bounds(r)}")
                    if r in instanced:
                        check(f"{name}, {mode}: the instancer is kept", has_instancer(Sdf.Layer.OpenAsAnonymous(out)))
                    del L, held
            r = renders[0]
            temp = os.path.join(os.path.dirname(r), os.path.basename(r).replace("_render.", "_proxy.publishing."))
            real = proxy._decimate
            proxy._decimate = lambda *a: (_ for _ in ()).throw(RuntimeError("decimation failed"))
            try:
                proxy.create(project, r)
                raised = ""
            except Exception as ex:
                raised = str(ex)
            proxy._decimate = real
            check("a failed build shows its own error", raised == "decimation failed", raised)
            check("a failed build leaves no temp file", not os.path.exists(temp))
            mod = sys.modules.pop("fast_simplification", None)
            sys.modules["fast_simplification"] = None
            try:
                proxy.create(project, r)
                raised = ""
            except ImportError as ex:
                raised = str(ex)
            sys.modules.pop("fast_simplification")
            if mod:
                sys.modules["fast_simplification"] = mod
            check("a missing package says how to install it", "pip install" in raised, raised)
            seen = []
            workbench.ProxyDialog.exec = lambda self: seen.append(self.estimate.text()) or QDialog.Accepted
            before = len(ERRORS)
            w.create_proxy(r); pump(0.8)
            check("the right-click flow runs its dialog and publishes", seen and len(ERRORS) == before,
                  ERRORS[before].splitlines()[-1] if len(ERRORS) > before else "")

        # ------------------------------------------------------------------ the project file
        section("Project file")
        from entity_model import Project
        top = os.path.dirname(os.path.dirname(C))
        pf = os.path.join(top, os.path.basename(C) + ".mzproject")
        if not os.path.exists(pf):
            with open(pf, "w", encoding="utf-8") as f:
                f.write("{}\n")
        check("a content folder finds its project file", Project(C).project_file == pf, str(Project(C).project_file))
        asset = assets[0] if assets else None
        if asset:
            w.open(asset)
            pump()
        w.open(pf)
        pump()
        check("opening it shows that project", w.browser.project and os.path.normcase(w.browser.project.root) ==
              os.path.normcase(C))
        check("a file of the same project stays open", asset is None or (w.current_doc() and
              os.path.normcase(w.current_doc().path) == os.path.normcase(asset)))
        check("the title names the project", os.path.basename(C) in w.windowTitle(), w.windowTitle())
        check("it's in Recent", os.path.normcase(pf) in [os.path.normcase(p) for p in w.recent()])
        lost = os.path.join(top, "nowhere.mzproject")
        with open(lost, "w", encoding="utf-8") as f:
            f.write("{}\n")
        w.open(lost)
        pump()
        check("one with no content folder changes nothing", os.path.normcase(w.browser.project.root) ==
              os.path.normcase(C))

        section("Exceptions inside the UI")
        check("none", not ERRORS, ERRORS[0].splitlines()[-1] if ERRORS else "")
    finally:
        sys.excepthook = sys.__excepthook__          # a crash of the tests themselves prints as usual
        for k, v in saved.items():
            settings.remove(k) if v is None else settings.setValue(k, v)
        shutil.rmtree(tmp, ignore_errors=True)

    failed = [r for r in RESULTS if not r[2]]
    print(f"\n{len(RESULTS) - len(failed)} of {len(RESULTS)} checks passed.")
    for sec, name, _, detail in failed:
        print(f"  FAIL {sec}: {name}" + (f"  ({detail})" if detail else ""))
    for e in ERRORS[:3]:
        print("\n" + e)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
