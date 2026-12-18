"""Tests for the render queue, against a small project built in a temp folder and a fake husk.

    python render/tests/run_tests.py [project root]

With a project root, it also lists that project's shots and reads what each renders with, read-only.
Nothing is rendered there and nothing is written to it. Runs offscreen in a few seconds.
"""
import json
import os
import shutil
import stat
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
RENDER = os.path.dirname(HERE)
REPO = os.path.dirname(RENDER)
sys.path.insert(0, RENDER)

from pxr import Gf, Sdf, Usd, UsdGeom, UsdRender  # noqa: E402

import husk_job as hj  # noqa: E402

FAILED = []


def check(cond, what):
    print(("  ok    " if cond else "  FAIL  ") + what)
    if not cond:
        FAILED.append(what)


# ------------------------------------------------------------------------------------------ fixture
def write_render_fragment(path, name, products):
    stage = Usd.Stage.CreateNew(path)
    stage.DefinePrim("/Render", "Scope")
    rs = UsdRender.Settings.Define(stage, f"/Render/{name}")
    rs.CreateResolutionAttr().Set(Gf.Vec2i(1920, 1080), 1001)  # as Houdini writes it: a sample, no default
    rs.CreateCameraRel().SetTargets([hj.SHOT_CAMERA])
    targets = []
    for pname, var_names in products:
        rp = UsdRender.Product.Define(stage, f"/Render/{name}/{pname}")
        rp.CreateProductNameAttr().Set(f"{pname.lower()}.exr")
        vs = []
        for v in var_names:
            UsdRender.Var.Define(stage, f"/Render/{name}/{pname}/{v}")
            vs.append(f"/Render/{name}/{pname}/{v}")
        rp.CreateOrderedVarsRel().SetTargets(vs)
        targets.append(rp.GetPath())
    rs.CreateProductsRel().SetTargets(targets)
    stage.GetRootLayer().Save()


def build_project(root):
    shutil.copy(os.path.join(REPO, "fragment_types.json"), root)
    c = os.path.join(root, "content", "alhambra")
    frag = os.path.join(c, "_fragments")
    for d in ("sets", "shots/kilo", "_fragments/render/render-final", "_fragments/render/render-animatic",
              "_fragments/camera/kilo-0010-cam"):
        os.makedirs(os.path.join(c, d), exist_ok=True)
    write_render_fragment(os.path.join(frag, "render/render-final/render-final_render.usda"), "Final",
                          [("Beauty", ["Color", "Albedo"])])
    write_render_fragment(os.path.join(frag, "render/render-animatic/render-animatic_render.usda"), "Animatic",
                          [("Beauty", ["Color"]), ("Depth", ["Z"])])
    cam = Usd.Stage.CreateNew(os.path.join(frag, "camera/kilo-0010-cam/kilo-0010-cam_camera.usda"))
    UsdGeom.Camera.Define(cam, "/Root")
    cam.SetDefaultPrim(cam.GetPrimAtPath("/Root"))
    cam.GetRootLayer().Save()

    s = Sdf.Layer.CreateNew(os.path.join(c, "sets", "set-alhambra.usda"))
    s.subLayerPaths.append("../_fragments/render/render-final/render-final_render.usda")
    Sdf.CreatePrimInLayer(s, "/World").specifier = Sdf.SpecifierDef
    s.GetPrimAtPath("/World").typeName = "Xform"
    Sdf.CreatePrimInLayer(s, "/World/Cameras").specifier = Sdf.SpecifierDef
    s.Save()

    for name, with_cam in (("kilo-0010", True), ("kilo-0020", False)):
        L = Sdf.Layer.CreateNew(os.path.join(c, "shots", "kilo", f"{name}.usda"))
        L.subLayerPaths.append("../../_fragments/render/render-animatic/render-animatic_render.usda")
        L.subLayerPaths.append("../../sets/set-alhambra.usda")
        L.startTimeCode, L.endTimeCode, L.timeCodesPerSecond = 1001, 1010, 24
        if with_cam:
            m = Sdf.CreatePrimInLayer(L, "/World/Cameras/Main")
            m.specifier = Sdf.SpecifierDef
            m.referenceList.Prepend(Sdf.Reference("../../_fragments/camera/kilo-0010-cam/kilo-0010-cam_camera.usda"))
            L.GetPrimAtPath("/World").specifier = Sdf.SpecifierOver
            L.GetPrimAtPath("/World/Cameras").specifier = Sdf.SpecifierOver
        L.Save()
    open(os.path.join(c, "shots", "kilo", "notes.usda"), "w").write("#usda 1.0\n")   # not a shot
    return root


FAKE_HUSK = r'''
import os, sys, time
a = sys.argv[1:]
def opt(k, d=None):
    return a[a.index(k) + 1] if k in a else d
outs = opt("-o").split(",")
f, n, i = int(opt("-f")), int(opt("-n")), int(opt("-i", "1"))
if "steamapps" in sys.argv[0].replace("\\", "/").lower() and os.environ.get("SteamAppId") != "502570":
    print("No licenses could be found to run this application."); sys.exit(3)
print("husk (fake) settings", opt("--settings"), "OUTPUT", os.environ.get("OUTPUT"))
for k in range(n):
    fr = f + k * i
    for o in outs:
        p = o.replace("$F4", "%04d" % fr)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "wb").close()
    print("ALF_PROGRESS %d%%" % int(100 * (k + 1) / n)); sys.stdout.flush()
    time.sleep(0.02)
sys.exit(int(os.environ.get("FAKE_HUSK_EXIT", "0")))
'''


def make_fake_husk(folder):
    os.makedirs(folder, exist_ok=True)
    py = os.path.join(folder, "fake_husk.py")
    open(py, "w").write(FAKE_HUSK)
    if os.name == "nt":
        exe = os.path.join(folder, "husk.bat")
        open(exe, "w").write(f'@"{sys.executable}" "{py}" %*\n')
    else:
        exe = os.path.join(folder, "husk")
        open(exe, "w").write(f'#!/bin/sh\nexec "{sys.executable}" "{py}" "$0" "$@"\n')
        os.chmod(exe, os.stat(exe).st_mode | stat.S_IEXEC)
        open(py, "w").write(FAKE_HUSK.replace("sys.argv[1:]", "sys.argv[2:]").replace("sys.argv[0]", "sys.argv[1]"))
    return exe


# -------------------------------------------------------------------------------------------- tests
def test_model(root):
    print("model")
    shots = hj.list_shots(root)
    check([s.name for s in shots] == ["kilo-0010", "kilo-0020"], "list_shots finds the two shots, not notes.usda")
    s1 = shots[0]
    check(hj.find_project_root(s1.path) == root, "find_project_root walks up to fragment_types.json")
    check((s1.start, s1.end, s1.fps) == (1001, 1010, 24), "the shot's frame range and fps are read")
    check(s1.folder == "alhambra" and s1.sequence == "kilo", "folder and sequence come from the path")

    info = hj.read_render_info(s1.path)
    check(sorted(s.name for s in info.settings) == ["Animatic", "Final"],
          "render settings from the shot's and the set's sublayers")
    fin = info.get("Final")
    check(fin.resolution == (1920, 1080), "resolution read at the earliest time sample")
    check(fin.camera == hj.SHOT_CAMERA and info.camera_ok and not info.problems, "camera Main found, no problems")
    check([p.name for p in fin.products] == ["Beauty"] and fin.products[0].vars == ["Color", "Albedo"],
          "products and their ordered vars")
    info2 = hj.read_render_info(shots[1].path)
    check(not info2.camera_ok and any("Main" in p for p in info2.problems), "a shot without a camera is reported")

    check(hj.pascal_to_token("Final") == "final", "Final → final")
    check(hj.pascal_to_token("AnimaticLow") == "animatic-low", "AnimaticLow → animatic-low")
    check(hj.pascal_to_token("Pass2") == "pass-2", "Pass2 → pass-2")

    out = os.path.join(root, "_out")
    job = hj.Job(s1, fin, out, "/x/husk", 1001, 1010)
    check(hj.next_version(out, s1) == 1, "first version is v001")
    o = job.outputs()
    check(o == [f"{out}/kilo/kilo-0010/3d/v001/kilo-0010_3d_final_v001.$F4.exr".replace("\\", "/")],
          "single product: <shot>_3d_<settings>_v###.$F4.exr in <seq>/<shot>/3d/v###/")
    anim = hj.Job(s1, info.get("Animatic"), out, "/x/husk", 1001, 1010)
    names = [os.path.basename(p) for p in anim.outputs()]
    check(names == ["kilo-0010_3d_animatic_beauty_v001.$F4.exr", "kilo-0010_3d_animatic_depth_v001.$F4.exr"],
          "several products: a product token each")
    a = job.args()
    check(a[:2] == ["--settings", "Final"] and a[-1].endswith("kilo-0010.usda"), "settings first, shot file last")
    check(a[a.index("-f") + 1] == "1001" and a[a.index("-n") + 1] == "10", "start frame and frame count")
    stepped = hj.Job(s1, fin, out, "/x/husk", 1001, 1010, step=4)
    check(stepped.count == 3 and stepped.frames == [1001, 1005, 1009], "a step gives the right frames")
    os.makedirs(os.path.join(out, "kilo", "kilo-0010", "3d", "v001"))
    os.makedirs(os.path.join(out, "kilo", "kilo-0010", "3d", "v007"))
    check(hj.next_version(out, s1) == 8, "next version follows the highest one on disk")
    shutil.rmtree(out)

    env = hj.husk_env({}, r"C:\Steam\steamapps\common\Houdini Indie\bin\husk.exe", root, out, None)
    check(env.get("SteamAppId") == hj.STEAM_APPID, "a Steam husk gets SteamAppId")
    check("SteamAppId" not in hj.husk_env({}, r"C:\Program Files\Side Effects Software\Houdini 22.0.1\bin\husk.exe",
                                          root, out, None), "a SideFX husk doesn't")
    check(hj.parse_progress("ALF_PROGRESS 42%") == 42 and hj.parse_progress("frame 3") is None, "ALF progress")
    check(hj.split_args('--res 960 540 -p 16') == ["--res", "960", "540", "-p", "16"], "extra arguments split")


def test_runner(root, steam_dir):
    print("runner")
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication
    import render_queue as rq
    QApplication.instance() or QApplication([])
    husk = make_fake_husk(steam_dir)
    s1 = hj.list_shots(root)[0]
    fin = hj.read_render_info(s1.path).get("Final")
    out = os.path.join(root, "_out")
    runner = rq.Runner()
    jobs = [hj.Job(s1, fin, out, husk, 1001, 1010), hj.Job(s1, fin, out, husk, 1001, 1003)]
    runner.jobs.extend(jobs)
    loop = QEventLoop()
    runner.idle.connect(loop.quit)
    QTimer.singleShot(30000, loop.quit)
    runner.start()
    loop.exec()
    j1, j2 = jobs
    check(j1.status == "done" and j2.status == "done", f"both jobs finish ({j1.status}, {j2.status})")
    check((j1.run_version, j2.run_version) == (1, 2), "each job takes the next free version")
    v1 = j1.folder(1)
    frames = sorted(f for f in os.listdir(v1) if f.endswith(".exr"))
    check(len(frames) == 10 and frames[0] == "kilo-0010_3d_final_v001.1001.exr", "ten frames, named by the spec")
    m = json.load(open(os.path.join(v1, hj.MANIFEST)))
    check(m["status"] == "done" and m["frames_written"] == 10 and m["exit_code"] == 0, "manifest records the result")
    check(m["usd_file"] == "content/alhambra/shots/kilo/kilo-0010.usda" and m["render_settings"] == "/Render/Final",
          "manifest records what was rendered")
    check(os.path.exists(os.path.join(v1, hj.LOG)) and "ALF_PROGRESS" in open(os.path.join(v1, hj.LOG)).read(),
          "husk's output is kept in husk.log")

    os.environ["FAKE_HUSK_EXIT"] = "5"
    bad = hj.Job(s1, fin, out, husk, 1001, 1001)
    runner.jobs.append(bad)
    loop2 = QEventLoop()
    runner.idle.connect(loop2.quit)
    QTimer.singleShot(30000, loop2.quit)
    runner.start()
    loop2.exec()
    del os.environ["FAKE_HUSK_EXIT"]
    check(bad.status == "failed" and json.load(open(os.path.join(bad.folder(3), hj.MANIFEST)))["status"] == "failed",
          "a non-zero exit marks the job and its manifest failed")
    return husk


def test_window(root, husk, ini, shot_png=None):
    print("window")
    from PySide6.QtCore import QSettings
    import render_queue as rq
    from PySide6.QtWidgets import QApplication
    if rq.theme:
        rq.theme.apply(QApplication.instance())
    settings = QSettings(ini, QSettings.IniFormat)           # never the user's own saved settings
    w = rq.Window(os.path.join(root, "content", "alhambra", "shots", "kilo", "kilo-0010.usda"), settings)
    w.husk_combo.setCurrentText(husk)
    w.output_edit.setText(os.path.join(root, "_out"))
    w._output_changed()
    check(w.project_root == root, "opens on a shot file and finds the project")
    check([s.name for s in w.selected_shots()] == ["kilo-0010"], "the shot it was opened on is selected")
    check(w.settings_combo.count() == 2, "the shot's render settings are listed")
    check(w.start_spin.value() == 1001 and w.end_spin.value() == 1010, "frames follow the shot's range")
    i = w.settings_combo.findText("Final")
    w.settings_combo.setCurrentIndex(i)
    check("kilo-0010_3d_final_v004" in w.preview.toPlainText(), "the preview shows the next file name")
    check(w.version_spin.text() == "v004", "the version box shows the next free version")
    w._add(start=False)
    check(len(w.runner.jobs) == 1 and w.table.rowCount() == 1, "Add to queue adds a row, and doesn't start it")
    check(w.runner.jobs[0].status == "queued" and w.start_btn.isEnabled(), "a queued job can be started")
    w.resize(1200, 860)
    w.show()
    if shot_png:
        w.grab().save(shot_png)
    w.close()


def test_real(project):
    print(f"read-only: {project}")
    root = hj.find_project_root(project)
    shots = hj.list_shots(root)
    print(f"  {len(shots)} shots")
    for s in shots:
        info = hj.read_render_info(s.path)
        names = ", ".join(x.name for x in info.settings) or "none"
        print(f"  {s.name}: frames {s.start}-{s.end}, settings {names}, camera {'ok' if info.camera_ok else 'missing'}")
        for p in info.problems:
            print(f"      {p}")


def main():
    tmp = tempfile.mkdtemp(prefix="render_queue_test_")
    try:
        os.makedirs(os.path.join(tmp, "project"))
        root = build_project(os.path.join(tmp, "project"))
        test_model(root)
        husk = test_runner(root, os.path.join(tmp, "steamapps", "common", "Houdini Indie", "bin"))
        test_window(root, husk, os.path.join(tmp, "settings.ini"), os.environ.get("RENDER_QUEUE_SCREENSHOT"))
        if len(sys.argv) > 1:
            test_real(sys.argv[1])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{'FAILED: ' + str(len(FAILED)) if FAILED else 'All passed.'}")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
