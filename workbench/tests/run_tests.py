"""Regression tests for the workbench, run against a real project tree.

    python workbench/tests/run_tests.py S:/2026/Alhambra

The project folder is the one holding fragment_types.json, with its content under content/<name>/. Its USD
files and the registry are copied to a temporary folder first: the project itself is only read. Textures
aren't copied, so materials look for them in vain; nothing here needs them.

Runs offscreen (no window). Needs the workbench's Python (setup.bat or setup_viewport.bat), and
fast-simplification for the proxy tests; the quad remesh ones run the installed Blender. Exits 1 if any check fails. Settings the tests touch are put back.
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

    import numpy as np
    from PySide6.QtCore import QPoint, QSettings, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication([])
    sys.excepthook = lambda *exc: ERRORS.append("".join(traceback.format_exception(*exc)))
    settings = QSettings("Myreze", "Workbench")
    saved = {k: settings.value(k) for k in ("tabs", "scene/hidden_columns", "scene/legend")}
    QMessageBox.warning = staticmethod(lambda *a, **k: None)
    QMessageBox.information = staticmethod(lambda *a, **k: None)
    QMessageBox.exec = lambda self: 0

    from pxr import Sdf, Usd, UsdGeom
    import proxy
    import proxy_mesh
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

        # ------------------------------------------------------------------ keys
        section("Viewport keys")
        if sets:
            from PySide6.QtWidgets import QLineEdit, QSpinBox
            w.open(sets[0]); pump(); st.set_view(S.SCENE); pump(1)
            vp = st.viewport
        if sets and vp:                                  # no viewport in the setup.bat environment
            w.activateWindow(); pump()

            def wires(widget):
                """Does W, pressed in widget, toggle the wireframe?"""
                widget.setFocus(); pump(0.1)
                was = vp.a_wire.isChecked()
                QTest.keyClick(widget, Qt.Key_W); pump(0.1)
                fired = vp.a_wire.isChecked() != was
                vp.a_wire.setChecked(was)
                return fired

            check("W works from the prim tree", wires(sc.tree))
            check("W works from the file browser", wires(w.browser))
            sc.tree.setFocus()
            QTest.mouseClick(vp.view, Qt.LeftButton, pos=QPoint(20, vp.view.height() - 20)); pump(0.2)
            check("a click in the viewport gives it the focus", app.focusWidget() is vp.view)
            check("W works in the viewport", wires(vp.view))
            edit, spin = QLineEdit(sc), QSpinBox(sc)
            edit.show(); spin.show()
            check("W typed in a text field is text", not wires(edit) and edit.text() == "w", edit.text())
            ortho = vp.a_ortho.isChecked()
            spin.setFocus(); spin.selectAll()
            QTest.keyClick(spin, Qt.Key_5); pump(0.1)
            check("5 typed in a number field is a number", spin.value() == 5 and vp.a_ortho.isChecked() == ortho)
            edit.deleteLater(); spin.deleteLater()
            st.set_view(S.SOURCE); pump(0.2)
            check("W does nothing where the viewport isn't shown", not wires(w.browser))
            st.set_view(S.SCENE); pump(0.5)

            shot = os.path.join(C, "keys_test.usda")     # a scene camera and a frame range
            with open(shot, "w") as f:
                f.write('#usda 1.0\n(\n    startTimeCode = 1\n    endTimeCode = 100\n)\n'
                        'def Camera "Cam"\n{\n    double3 xformOp:translate = (0, 0, 20)\n'
                        '    uniform token[] xformOpOrder = ["xformOp:translate"]\n}\ndef Cube "Cube"\n{\n}\n')
            w.open(shot); pump(1); st.set_view(S.SCENE); pump(0.5)
            tl, view = vp.timeline, vp.view
            vp.use_camera("/Cam"); pump(0.3)

            def plays(widget):
                """Does Space, pressed in widget, start playback, and Space again stop it?"""
                widget.setFocus(); pump(0.1)
                QTest.keyClick(widget, Qt.Key_Space); pump(0.1)
                on = tl.direction == 1
                QTest.keyClick(widget, Qt.Key_Space); pump(0.1)
                return on and not tl.direction

            check("Space plays and stops from the prim tree", plays(sc.tree))
            check("and from a button, without pressing it", plays(sc.legend_btn) and not sc.legend_btn.isChecked())
            middle = view.rect().center()
            for button in (Qt.LeftButton, Qt.MiddleButton, Qt.RightButton):
                QTest.mouseClick(view, button, pos=middle); pump(0.1)
            check("a click keeps the scene camera", vp.camera_path() == "/Cam" and
                  vp.model.viewSettings.cameraPrim is not None)
            frame = tl.frame
            QTest.keyClick(view, Qt.Key_Right); pump(0.1)
            check("and the arrows step after it", tl.frame == frame + 1 and vp.camera_path() == "/Cam")
            QTest.mousePress(view, Qt.LeftButton, pos=middle)
            QTest.mouseMove(view, middle + QPoint(2, 0)); pump(0.1)
            check("nor does a hand's tremor leave it", vp.camera_path() == "/Cam")
            QTest.mouseMove(view, middle + QPoint(40, 10)); pump(0.1)
            QTest.mouseRelease(view, Qt.LeftButton, pos=middle + QPoint(40, 10)); pump(0.1)
            check("a drag leaves it for the free camera", vp.camera_path() == "" and
                  vp.model.viewSettings.cameraPrim is None)
            w.open(sets[0]); pump(0.5)
            os.remove(shot)

        # ------------------------------------------------------------------ leaving a scene camera
        section("Leaving a camera")
        if sets and vp:
            from pxr import Gf, Usd, UsdGeom
            shown = vp.model.stage                           # kept, and put back below
            cs = Usd.Stage.CreateInMemory()
            UsdGeom.SetStageUpAxis(cs, UsdGeom.Tokens.y)
            UsdGeom.Cube.Define(cs, "/Box")
            for name, projection in (("Tele", "perspective"), ("Flat", "orthographic")):
                c = UsdGeom.Camera.Define(cs, "/" + name)
                c.CreateProjectionAttr(projection)
                c.CreateFocalLengthAttr(200.0)
                c.AddTranslateOp().Set(Gf.Vec3d(1, 2, 30))
            vp.set_stage(cs); pump(0.5)
            free = lambda: vp.model.viewSettings.freeCamera
            left_at = []                                     # where the free camera starts, before the drag turns it

            def note_start():
                free()._pushToCameraTransform()
                left_at.append(free()._camera.transform.ExtractTranslation())

            def drag():
                vp.view.signalSwitchedToFreeCam.connect(note_start)
                QTest.mousePress(vp.view, Qt.LeftButton, pos=QPoint(20, 20))
                QTest.mouseMove(vp.view, QPoint(40, 20))
                vp.view.signalSwitchedToFreeCam.disconnect(note_start)

            ways = {"dragging": drag,
                    "a viewpoint": lambda: vp.look_from("Front"),
                    "the camera menu": lambda: vp.use_camera("")}
            for way, leave in ways.items():
                vp.use_camera("/Tele"); vp.view.resolveCamera()     # as drawing does; offscreen nothing draws
                seen = vp.view._lastComputedGfCamera
                lens = seen.GetFieldOfView(Gf.Camera.FOVVertical) if seen else 0
                leave(); pump(0.1)
                if way == "dragging":
                    QTest.mouseRelease(vp.view, Qt.LeftButton, pos=QPoint(40, 20)); pump(0.1)
                    check("a drag leaves the camera from where it stands",
                          left_at and Gf.IsClose(left_at[0], Gf.Vec3d(1, 2, 30), 1e-3), str(left_at))
                check("%s leaves the camera with the default field of view" % way,
                      0 < lens < 20 and vp.model.viewSettings.cameraPrim is None and abs(free().fov - 60) < 0.01,
                      "%s -> %s" % (lens, free().fov))
            vp.use_camera("/Flat"); vp.view.resolveCamera()
            height = vp.view._lastComputedGfCamera.verticalAperture * Gf.Camera.APERTURE_UNIT
            vp.look_from("Front"); pump(0.1)
            check("leaving an orthographic camera keeps its height",
                  free().orthographic and abs(free().fov - height) < 1e-3, "%s -> %s" % (height, free().fov))
            vp.set_stage(shown); pump(0.5)

        # ------------------------------------------------------------------ light guides
        section("Light guides")
        import light_guides as LG
        from pxr import Gf, Usd, UsdGeom, UsdLux
        ls = Usd.Stage.CreateInMemory()
        UsdGeom.SetStageUpAxis(ls, UsdGeom.Tokens.y)
        now = Usd.TimeCode.EarliestTime()

        def reach(prim):
            """The box around a light's lines, as (size, middle)."""
            r = Gf.Range3d()
            for p in LG.light_lines(prim, now, 1.0):
                r.UnionWith(p)
            return r.GetSize(), r.GetMidpoint()

        rect = UsdLux.RectLight.Define(ls, "/Lights/Rect")
        rect.CreateWidthAttr().Set(4.0, 1001)              # a sample at the start frame only, as Houdini writes it
        rect.CreateHeightAttr(2.0)
        rect.AddTranslateOp().Set(Gf.Vec3d(10, 0, 0))
        rect.AddScaleOp().Set(Gf.Vec3f(2, 1, 1))
        size, mid = reach(rect.GetPrim())
        check("an area light has its real size, scale included", Gf.IsClose(size, Gf.Vec3d(8, 2, 1), 1e-4), str(size))
        check("it stands where the light does, pointing down -Z", Gf.IsClose(mid, Gf.Vec3d(10, 0, -0.5), 1e-4), str(mid))
        ball = UsdLux.SphereLight.Define(ls, "/Lights/Ball")
        ball.CreateRadiusAttr(3.0)
        check("a sphere light has its radius", Gf.IsClose(reach(ball.GetPrim())[0], Gf.Vec3d(6), 1e-4))
        ball.CreateTreatAsPointAttr(True)
        point = reach(ball.GetPrim())[0]
        check("a point light is a small mark", 0 < max(point) < 1, str(point))
        UsdLux.ShapingAPI.Apply(ball.GetPrim()).CreateShapingConeAngleAttr(30.0)
        check("a spotlight has its cone", reach(ball.GetPrim())[0][2] > max(point))
        sky = ls.DefinePrim("/Lights/Sky", "KarmaSkyDomeLight")      # a type only Houdini knows
        UsdLux.DistantLight.Define(ls, "/Lights/Sun")
        UsdLux.DiskLight.Define(ls, "/Lights/Disk")
        UsdLux.CylinderLight.Define(ls, "/Lights/Tube")
        UsdGeom.Cube.Define(ls, "/Lights/Box")
        found = {p.GetName() for p in LG.find_lights(ls)}
        check("every light is found, Karma's sky too", found == {"Rect", "Ball", "Sky", "Sun", "Disk", "Tube"}, str(found))
        check("every light draws whole lines", all(
            n and n % 2 == 0 for n in (len(LG.light_lines(p, now, 1.0)) for p in LG.find_lights(ls))))
        UsdGeom.Imageable(ls.GetPrimAtPath("/Lights/Sun")).MakeInvisible()
        sky.CreateAttribute("visibility", __import__("pxr").Sdf.ValueTypeNames.Token).Set("invisible")
        check("an invisible light isn't drawn", not LG.light_lines(ls.GetPrimAtPath("/Lights/Sun"), now, 1.0)
              and not LG.light_lines(sky, now, 1.0))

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
                    out, report = proxy.create(project, r, proxy.Settings(merge=merge))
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
            real = proxy_mesh.decimate
            proxy_mesh.decimate = lambda *a: (_ for _ in ()).throw(RuntimeError("decimation failed"))
            try:
                proxy.create(project, r)
                raised = ""
            except Exception as ex:
                raised = str(ex)
            proxy_mesh.decimate = real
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

            section("Create proxy: normals and un-subdivide")
            smallest = min(renders, key=os.path.getsize)
            tmp_out = os.path.join(tmp, "built.usdc")

            def built(**kw):
                """(stats, points, counts, indices, normals, their interpolation) of smallest's proxy."""
                stats = proxy.build(smallest, tmp_out, proxy.Settings(**kw))
                held = Usd.Stage.Open(Sdf.Layer.OpenAsAnonymous(tmp_out))
                m = UsdGeom.Mesh(held.GetPrimAtPath("/Root/ProxyMesh"))
                return (stats, np.array(m.GetPointsAttr().Get(), float), np.array(m.GetFaceVertexCountsAttr().Get()),
                        np.array(m.GetFaceVertexIndicesAttr().Get()), m.GetNormalsAttr().Get(), m.GetNormalsInterpolation())

            def volume(p, c, i):                         # positive when the faces point outwards, right-handed
                t, _ = proxy_mesh.triangles(c, i)
                return float((p[t[:, 0]] * np.cross(p[t[:, 1]], p[t[:, 2]])).sum())
            _s, p, c, i, n, _k = built(normals="flat")
            check("flat writes no normals", n is None)
            check("a left-handed render mesh merges with its faces outwards", volume(p, c, i) > 0)
            _s, p, c, i, n, kind = built(normals="smooth", angle=180)
            check("smooth at 180: one unit normal a point", kind == "vertex" and len(n) == len(p) and
                  np.allclose(np.linalg.norm(n, axis=1), 1, atol=1e-3))
            t, _ = proxy_mesh.triangles(c, i)
            face = np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]])
            check("and they point outwards", ((np.array(n)[t].mean(1) * face).sum(1) > 0).mean() > 0.98)
            _s, p, c, i, n, kind = built(normals="smooth", angle=30)
            check("smooth to an angle: one a corner", kind == "faceVarying" and len(n) == len(i))

            cube = (np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], float), np.full(6, 4),
                    np.array([0, 1, 3, 2, 4, 6, 7, 5, 0, 4, 5, 1, 2, 3, 7, 6, 0, 2, 6, 4, 1, 5, 7, 3]))
            flat, _k = proxy_mesh.smooth_normals(*cube, 30)
            check("a cube smoothed to 30 degrees keeps its corners", np.allclose(np.abs(flat).max(1), 1))

            def refine(p, c, x):
                """One level of subdivision, as Catmull-Clark cuts the faces (the points stay on them)."""
                pts, mid, out, at = [list(q) for q in p], {}, [], 0
                for k in c:
                    f = [int(v) for v in x[at:at + k]]
                    at += k
                    pts.append(np.mean([pts[v] for v in f], axis=0))
                    centre, m = len(pts) - 1, []
                    for a, b in zip(f, f[1:] + f[:1]):
                        if (min(a, b), max(a, b)) not in mid:
                            pts.append(np.mean([pts[a], pts[b]], axis=0))
                            mid[min(a, b), max(a, b)] = len(pts) - 1
                        m.append(mid[min(a, b), max(a, b)])
                    for j in range(k):
                        out += [f[j], m[j], centre, m[j - 1]]
                return np.array(pts), np.full(len(out) // 4, 4), np.array(out)
            g = np.arange(20).reshape(4, 5)
            grid = (np.array([[k // 5, 0, k % 5] for k in range(20)], float), np.full(12, 4),
                    np.stack([g[:-1, :-1], g[1:, :-1], g[1:, 1:], g[:-1, 1:]], -1).reshape(-1))
            tet = (np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1.0]]), np.full(4, 3),
                   np.array([0, 2, 1, 0, 1, 3, 1, 2, 3, 0, 3, 2]))
            for name, m in (("a cube", cube), ("an open grid", grid), ("a triangle mesh", tet)):
                fine = refine(*refine(*refine(*m)))
                p, c, i, exact = proxy_mesh.unsubdivide(*fine, 3)
                check(f"{name} subdivided three times comes back whole", exact and len(c) == len(m[1]) and
                      {tuple(q) for q in p.round(6)} == {tuple(q) for q in m[0].round(6)}, f"{len(c)} faces")
            p, c, i = refine(*refine(*cube))
            sphere = p - 0.5
            sphere /= np.linalg.norm(sphere, axis=1, keepdims=True)
            t, _ = proxy_mesh.triangles(c, i)
            p, c, i, exact = proxy_mesh.unsubdivide(sphere, np.full(len(t), 3), t.ravel(), 2)
            check("a triangulated subdivided mesh comes back whole", exact and len(c) == 6 and set(c) == {4},
                  f"{len(c)} faces, exact {exact}")
            for r in renders:
                s = proxy.build(r, tmp_out, proxy.Settings(method="unsubdivide"))
                check(f"{os.path.basename(r)} un-subdivides, bounds kept", s["after"] < s["before"] and
                      close(bounds(tmp_out), bounds(r), 0.05), f"{s['before']} -> {s['after']}")

            section("Create proxy: quad remesh")
            if check("Blender is found", bool(proxy_mesh.blender())):
                for r in sorted(renders, key=os.path.getsize)[:3]:
                    s = proxy.build(r, tmp_out, proxy.Settings(method="quads", keep=0.2))
                    held = Usd.Stage.Open(Sdf.Layer.OpenAsAnonymous(tmp_out))
                    m = UsdGeom.Mesh(held.GetPrimAtPath("/Root/ProxyMesh"))
                    check(f"{os.path.basename(r)}: all quads, near the count asked for", s["refused"] == 0 and
                          set(m.GetFaceVertexCountsAttr().Get()) == {4} and 0.5 < s["after"] / s["before"] / 0.2 < 1.5,
                          str(s))
                    check(f"{os.path.basename(r)}: bounds kept", close(bounds(tmp_out), bounds(r), 0.1))

            section("Create proxy: the panel")

            def settle(panel, limit=60):
                end = time.time() + limit
                pump(0.05)
                while w.stage.proxy is panel and (panel.asked or panel.timer.isActive() or panel.saving) and \
                        time.time() < end:
                    pump(0.05)
            before = len(ERRORS)
            by_folder = {}
            for r in renders:
                by_folder.setdefault(os.path.dirname(r), []).append(r)
            single = next((f[0] for f in by_folder.values() if len(f) == 1), None) or smallest
            several = next((d for d, f in by_folder.items() if len(f) > 1), None)
            disk = snapshot(os.path.dirname(C))
            w.create_proxy(single)
            panel = st.proxy
            if check("it opens on the render file, in Scene", panel is not None and st.view_index == S.SCENE and
                     os.path.normcase(w.current_doc().path) == os.path.normcase(os.path.normpath(single))):
                settle(panel)
                check("the first proxy is previewed", panel.shown and st.stage is panel.stage and
                      bool(st.stage.GetPrimAtPath("/Root/Geo/Proxy").GetAllChildren()), panel.error)
                was = panel.built[panel.current][2]["after"]
                panel.keep.setValue(3)
                settle(panel)
                now = panel.built[panel.current][2]["after"]
                check("a change is previewed", now < was, f"{was} -> {now}")
                panel.normals.setCurrentIndex(1)
                settle(panel)
                check("smooth normals are previewed", any(UsdGeom.Mesh(q).GetNormalsAttr().HasAuthoredValue()
                      for q in Usd.PrimRange(st.stage.GetPrimAtPath("/Root/Geo/Proxy")) if q.IsA(UsdGeom.Mesh)))
                panel.keep.setValue(20)
                pump(0.3)
                panel.keep.setValue(5)                   # while the last one may still be building
                settle(panel)
                check("the last change wins", panel.fresh(panel.current) and panel.settings().keep == 0.05)
                check("previewing writes nothing into the project", snapshot(os.path.dirname(C)) == disk)
                shown = Sdf.Layer.OpenAsAnonymous(panel.shown)
                previewed = shown.ExportToString().split("def ", 1)[1]
                del shown                                # it keeps the preview file open
                folder = panel.folder
                panel.save([panel.current])
                pump(0.8)
                L = Sdf.Layer.OpenAsAnonymous(proxy.proxy_path(single))
                check("Save publishes what was previewed", L.ExportToString().split("def ", 1)[1] == previewed)
                check("and closes the panel", st.proxy is None and st.stage is not None and
                      not st.stage.GetPrimAtPath("/Root/Geo/Proxy"))
                pump(0.3)
                check("the previews are cleaned up", not os.path.exists(folder))
            if several:
                w.create_proxy(several)
                panel = st.proxy
                settle(panel)
                panel.fileChosen.emit(panel.renders[1])
                settle(panel)
                check("another file of the folder is previewed", st.proxy is panel and panel.current ==
                      panel.renders[1] and st.stage is panel.stage and panel.fresh(panel.current))
                start = time.time()
                panel.save(panel.renders)
                settle(panel)
                pump(0.5)
                check("Save all publishes every one", st.proxy is None and all(
                    os.path.getmtime(proxy.proxy_path(r)) >= start - 1 for r in panel.renders))
                w.create_proxy(several)
                pump(0.1)
                w.open(sets[0] if sets else assets[0])
                pump()
                check("opening another file closes the panel", st.proxy is None)
            check("no exceptions", len(ERRORS) == before, ERRORS[before].splitlines()[-1] if len(ERRORS) > before else "")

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
