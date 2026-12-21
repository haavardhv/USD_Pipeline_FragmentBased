"""Tests for the render queue, against a small project built in a temp folder and a fake husk.

    python render/tests/run_tests.py [project root]

With a project root, it also lists that project's shots and reads what each renders with, read-only.
Nothing is rendered there and nothing is written to it. Runs offscreen in a few seconds.
"""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
RENDER = os.path.dirname(HERE)
REPO = os.path.dirname(RENDER)
sys.path.insert(0, RENDER)

from pxr import Gf, Sdf, Usd, UsdGeom, UsdRender  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402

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
    camera = UsdGeom.Camera.Define(cam, "/Root")
    camera.CreateHorizontalApertureAttr().Set(36.0)     # 16:9
    camera.CreateVerticalApertureAttr().Set(20.25)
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
        if os.environ.get("FAKE_HUSK_EXR"):              # a real EXR: a warm ramp, brighter each frame
            import numpy as np, OpenEXR
            img = np.zeros((36, 64, 3), np.float32)
            img[..., 0] = np.linspace(0, 2 + k, 64, dtype=np.float32)
            img[..., 1] = img[..., 0] * 0.5
            img[..., 2] = 0.1
            OpenEXR.File({"type": OpenEXR.scanlineimage}, {"RGB": img}).write(p)
        else:
            open(p, "wb").close()
    print("ALF_PROGRESS %d%%" % int(100 * (k + 1) / n)); sys.stdout.flush()
    time.sleep(0.02)
sys.exit(int(os.environ.get("FAKE_HUSK_EXIT", "0")))
'''


PNG = "iVBORw0KGgoAAAANSUhEUgAAAEAAAAAkCAIAAAC2bqvFAAAASElEQVR4Xu3RwQkAIBADQbXg6/8pVjEIOxUk7J6Z9bPz8/inA1oFtApoFdAqoFVAq4BWAa0CWgW0CmgV0CqgVUCrgFYBrQLaBehCAZLOMpDlAAAAAElFTkSuQmCC"

FAKE_USDRECORD = r'''
import base64, os, sys
a = sys.argv[1:]
def opt(k, d=None):
    return a[a.index(k) + 1] if k in a else d
if "--help" in a:
    print("usage: usdrecord [-h] [--renderer {Storm,GL}] [--imageWidth IMAGEWIDTH] usdFilePath outputImagePath")
    sys.exit(0)
usd, out = a[-2], a[-1]
assert os.path.isfile(usd), usd
assert os.path.isfile(opt("--sessionLayer")), "session layer missing"
assert opt("--camera") == "/World/Cameras/Main"
spec = opt("--frames")
rng, _, stride = spec.partition("x")
f0, f1 = (int(x) for x in rng.split(":"))
step = int(stride or 1)
data = base64.b64decode("PNG_DATA")
print("usdrecord (fake)", " ".join(a))
for fr in range(f0, f1 + 1, step):
    p = out.replace("####", "%04d" % fr)
    with open(p, "wb") as f:
        f.write(data)
sys.exit(int(os.environ.get("FAKE_USDRECORD_EXIT", "0")))
'''


def make_fake_usdrecord(env_root):
    """A conda-like environment: Library/bin/usdrecord (the script) beside usdrecord.cmd (the launcher that
    runs whatever python is on PATH), and the environment's own Python. Returns the .cmd, as found on disk."""
    bindir = os.path.join(env_root, "Library", "bin")
    os.makedirs(bindir, exist_ok=True)
    open(os.path.join(bindir, "usdrecord"), "w").write(FAKE_USDRECORD.replace("PNG_DATA", PNG))
    cmd = os.path.join(bindir, "usdrecord.cmd")
    open(cmd, "w").write("@python %~dp0usdrecord %*\n")
    if os.name == "nt":
        shutil.copy(sys.executable, os.path.join(env_root, "python.exe"))
    else:
        os.makedirs(os.path.join(env_root, "bin"), exist_ok=True)
        os.symlink(sys.executable, os.path.join(env_root, "bin", "python3"))
    return cmd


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
    check(abs(info.camera_aspect - 16 / 9) < 1e-6, "the camera's aspect is read from its aperture")
    check(fin.camera == hj.SHOT_CAMERA and info.camera_ok and not info.problems, "camera Main found, no problems")
    check([p.name for p in fin.products] == ["Beauty"] and fin.products[0].vars == ["Color", "Albedo"],
          "products and their ordered vars")
    info2 = hj.read_render_info(shots[1].path)
    check(not info2.camera_ok and any("Main" in p for p in info2.problems), "a shot without a camera is reported")
    bare = hj.RenderInfo([], True, [], ["No render settings under /Render"])
    check(bare.problems_for(hj.KARMA) and not bare.problems_for(hj.STORM),
          "missing render settings stop Karma, not a Storm greybox")

    check(hj.pascal_to_token("Final") == "final", "Final → final")
    check(hj.pascal_to_token("AnimaticLow") == "animatic-low", "AnimaticLow → animatic-low")
    check(hj.pascal_to_token("Pass2") == "pass-2", "Pass2 → pass-2")

    out = os.path.join(root, "_out")
    job = hj.Job(s1, fin, out, "/x/husk", 1001, 1010)
    check(hj.next_version(out, s1) == 1, "first version is v001")
    o = job.outputs()
    check(o == [f"{out}/kilo/kilo-0010/3d/v001/kilo-0010_3d_v001.$F4.exr".replace("\\", "/")],
          "single product: <shot>_3d_v###.$F4.exr in <seq>/<shot>/3d/v###/, no settings token")
    anim = hj.Job(s1, info.get("Animatic"), out, "/x/husk", 1001, 1010)
    names = [os.path.basename(p) for p in anim.outputs()]
    check(names == ["kilo-0010_3d_beauty_v001.$F4.exr", "kilo-0010_3d_depth_v001.$F4.exr"],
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
    check(len(frames) == 10 and frames[0] == "kilo-0010_3d_v001.1001.exr", "ten frames, named by the spec")
    m = json.load(open(os.path.join(v1, hj.MANIFEST)))
    check(m["status"] == "done" and m["frames_written"] == 10 and m["exit_code"] == 0, "manifest records the result")
    check(m["usd_file"] == "content/alhambra/shots/kilo/kilo-0010.usda" and m["render_settings"] == "/Render/Final",
          "manifest records what was rendered")
    t = j1.timing or {}
    check(t.get("per_frame") is not None and 0.0 <= t["per_frame"] < 1.0 and t.get("first_frame") is not None and
          t.get("left") == 0.0, f"timing from the frames' file times: first frame, then per frame ({t})")
    mt = m.get("timing") or {}
    check(mt.get("seconds_per_frame") == t.get("per_frame") and mt.get("total_seconds", -1) >= 0 and
          "first_frame_seconds" in mt, f"the manifest records the timing ({mt})")
    check(hj.duration(0.42) == "0.4 s" and hj.duration(65) == "1:05" and hj.duration(3723) == "1:02:03",
          "durations read as people read them")
    log = os.path.join(v1, j1.log_name)
    check(j1.log_name == "husk.log" and os.path.exists(log) and "ALF_PROGRESS" in open(log).read(),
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


def test_karma_movie(root, husk):
    print("karma movie")
    try:
        import OpenEXR, PyOpenColorIO  # noqa: F401
    except ImportError:
        print("  skip  no OpenEXR or opencolorio here, so no Karma movie test")
        return
    import render_queue as rq
    ff = (hj.find_ffmpeg() or [""])[0]
    if not ff:
        print("  skip  no ffmpeg here, so no Karma movie test")
        return
    s1 = hj.list_shots(root)[0]
    fin = hj.read_render_info(s1.path).get("Final")
    out = os.path.join(root, "_out_movie")      # its own, so the window test sees the versions it expects
    runner = rq.Runner()
    os.environ["FAKE_HUSK_EXR"] = "1"
    job = hj.Job(s1, fin, out, husk, 1001, 1005, step=2, movie=True, ffmpeg=ff)
    plain = hj.Job(s1, fin, out, husk, 1001, 1001)
    run_jobs(runner, [job, plain])
    del os.environ["FAKE_HUSK_EXR"]
    mp4 = job.movie_path(job.run_version)
    check(job.status == "done" and job.movie == os.path.basename(mp4) and os.path.getsize(mp4) > 0,
          f"a Karma job makes its MP4 beside the EXRs ({job.movie_error or 'ok'})")
    m = json.load(open(os.path.join(job.folder(job.run_version), hj.MANIFEST)))
    check(m["movie"] == job.movie and "ACES" in m["movie_view"], "the manifest names the movie and its view")
    r = subprocess.run([ff, "-hide_banner", "-i", mp4], capture_output=True, text=True)
    check("h264" in r.stderr and "64x36" in r.stderr and "bt709" in r.stderr,
          "H.264 at the frames' size, tagged BT.709")
    frames = subprocess.run([ff, "-v", "error", "-i", mp4, "-map", "0:v", "-c", "copy", "-f", "null", "-"],
                            capture_output=True, text=True)
    check(frames.returncode == 0, "the movie decodes")
    png = os.path.join(root, "_frame.png")
    subprocess.run([ff, "-v", "error", "-y", "-i", mp4, "-frames:v", "1", "-update", "1", png], check=True)
    img = QImage(png)
    left, right = QColor(img.pixel(1, 18)), QColor(img.pixel(62, 18))
    check(img.width() == 64 and left.red() < 40 and right.red() > 200 and right.red() < 256 and right.blue() < right.red(),
          f"tone-mapped through OCIO: dark to warm, highlights not clipped to white ({left.name()} → {right.name()})")
    os.remove(png)
    check(plain.movie is None and "movie" not in json.load(open(os.path.join(plain.folder(plain.run_version),
                                                                             hj.MANIFEST))),
          "a Karma job without the tick makes no movie")
    bad = hj.Job(s1, fin, out, husk, 1001, 1002, movie=True, ffmpeg=ff)   # empty files, not EXRs
    run_jobs(runner, [bad])
    check(bad.status == "done" and bad.movie is None and bad.movie_error, f"frames that can't be read: the frames are "
          f"still done, and the manifest says why there's no movie ({bad.movie_error})")


def run_jobs(runner, jobs):
    from PySide6.QtCore import QEventLoop, QTimer
    runner.jobs.extend(jobs)
    loop = QEventLoop()
    runner.idle.connect(loop.quit)
    QTimer.singleShot(60000, loop.quit)
    runner.start()
    loop.exec()
    runner.idle.disconnect(loop.quit)


def test_storm(root, tool_dir):
    print("storm greybox")
    import render_queue as rq
    rec = make_fake_usdrecord(tool_dir)
    s1 = hj.list_shots(root)[0]
    out = os.path.join(root, "_out_storm")
    ff = (hj.find_ffmpeg() or [""])[0]
    opts = hj.StormOptions("proxy", "scene", 1280, "low", True, ff, s1.fps)
    job = hj.Job(s1, None, out, rec, 1001, 1010, renderer=hj.STORM, storm=opts)
    prog, args = job.program()
    script = os.path.join(os.path.dirname(rec), "usdrecord")
    own = os.path.join(tool_dir, "python.exe") if os.name == "nt" else os.path.join(tool_dir, "bin", "python3")
    check(args[0] == script and prog == own,
          f"usdrecord.cmd is bypassed: its script runs in the environment's own Python ({prog})")
    env = job.environment({"PATH": "/usr/bin", "PYTHONPATH": "/elsewhere", "PYTHONHOME": "/x"})
    check("PYTHONPATH" not in env and "PYTHONHOME" not in env and env["PYTHONNOUSERSITE"] == "1",
          "no other Python's packages can leak in")
    check(env["PATH"].split(os.pathsep)[0] == tool_dir and os.path.join(tool_dir, "Library", "bin") in env["PATH"],
          "the environment's own folders come first on PATH, as activation would set them")
    check(args[args.index("--frames") + 1] == "1001:1010" and args[args.index("--purposes") + 1] == "proxy",
          "frames and purposes")
    check("--disableCameraLight" in args and args[args.index("--colorCorrectionMode") + 1] == "sRGB",
          "the shot's lights, sRGB")
    check(args[-1].endswith("/kilo/kilo-0010/3d/v001/kilo-0010_3d_v001.####.png"),
          "output: <shot>_3d_v###.####.png")
    check(job.label == "Greybox" and "--renderer" not in job.args() and
          job.args()[job.args().index("--complexity") + 1] == "low", "a greybox is plain Storm, at low complexity")
    check(hj.height_for(1920, 16 / 9) == 1080 and hj.height_for(1280, 2.39) == 536 and hj.height_for(960, None) is None,
          "image heights follow the camera's aspect, rounded to even")
    stepped = hj.Job(s1, None, out, rec, 1001, 1010, step=3, renderer=hj.STORM, storm=opts)
    check(stepped.args()[stepped.args().index("--frames") + 1] == "1001:1010x3", "a step becomes usdrecord's x")

    check(hj.StormOptions(light="camera").light == "dome", "only the dome work light and the shot's lights exist")
    lit = Sdf.Layer.CreateAnonymous("lit.usda")
    lit.ImportFromString('''#usda 1.0
def Xform "World" {
    def Scope "Lighting" {
        def Xform "Natural" {
            def DomeLight "Sky" {
            }
        }
    }
}''')
    dome = hj.Job(s1, None, out, rec, 1001, 1010, renderer=hj.STORM, storm=hj.StormOptions("proxy", "dome", fps=24))
    check(hj.StormOptions().light == "dome" and "--disableCameraLight" in dome.args(),
          "the dome work light is the default, without the camera light")
    dome.version = 9
    dome.write_session(9)
    sess_path = dome.session_path(9)
    sess = Sdf.Layer.FindOrOpen(sess_path)
    st = Usd.Stage.Open(lit, sess)
    work = st.GetPrimAtPath("/RenderQueueClay/WorkDome")
    tex = work.GetAttribute("inputs:texture:file").Get() if work else None
    check(work and work.GetTypeName() == "DomeLight" and tex and os.path.isfile(tex.resolvedPath),
          "the dome work light is in the session layer, its texture beside it")
    check(not st.GetPrimAtPath("/World/Lighting").IsActive(), "with the dome work light, the shot's lights are off")
    hdr = open(os.path.join(dome.folder(9), hj.WORKLIGHT), "rb").read()
    check(hdr.startswith(b"#?RADIANCE") and b"-Y 128 +X 256" in hdr and len(hdr.split(b"\n\n", 1)[1]) > 128 * 256 * 4 - 64,
          "the work light texture is a 256x128 Radiance HDR")
    def decode(i):
        body = hdr[hdr.index(b"+X 256\n") + 7:]
        r, g, b, e = body[4 * i:4 * i + 4]
        return 0.0 if e == 0 else (r + 0.5) * 2.0 ** (e - 136)
    zen, key_px, ground = decode(128), None, decode(127 * 256 + 128)
    ke, ka = hj.WORK_KEY[1], hj.WORK_KEY[2]
    row, col = int((90 - ke) / 180 * 128), int((ka + 180) / 360 * 256)
    key_px = decode(row * 256 + col)
    check(key_px > 3 > zen > ground and abs(zen - hj.worklight_radiance(89.3, 0.7)) < 0.05,
          f"bright patch, brighter sky above, dark ground ({key_px:.2f}, {zen:.2f}, {ground:.2f})")
    shutil.rmtree(dome.folder(9))
    for scene_lights, what in ((True, "the shot's lights stay on"), (False, "camera light only switches them off")):
        sess = Sdf.Layer.CreateAnonymous(".usda")
        sess.ImportFromString(hj.clay_session_layer(scene_lights))
        st = Usd.Stage.Open(lit, sess)
        dome = st.GetPrimAtPath("/World/Lighting/Natural/Sky")
        check(bool(dome) == scene_lights and st.GetPrimAtPath("/World/Lighting").IsActive() == scene_lights,
              f"{what}: the dome light is {'there' if scene_lights else 'inactive'}")
    L = Sdf.Layer.CreateAnonymous(".usda")
    check(L.ImportFromString(hj.clay_session_layer()), "the clay session layer parses")
    from pxr import UsdShade
    asset = Sdf.Layer.CreateAnonymous("asset.usda")
    asset.ImportFromString('''#usda 1.0
(defaultPrim = "Root")
def Xform "Root" (kind = "component") {
    def Scope "Geo" (prepend apiSchemas = ["MaterialBindingAPI"]) {
        rel material:binding = </Root/Mtl/Red>
        def Mesh "Body" {
        }
    }
    def Scope "Mtl" {
        def Material "Red" {
        }
    }
}''')
    shot = Sdf.Layer.CreateAnonymous("shot.usda")
    shot.ImportFromString(f'''#usda 1.0
def Xform "World" {{
    def Xform "Crate" (references = @{asset.identifier}@) {{
    }}
    def Xform "CrateB" (instanceable = true
        references = @{asset.identifier}@) {{
    }}
}}''')
    stage = Usd.Stage.Open(shot, L)
    for path, what in (("/World/Crate/Geo/Body", "an asset's own binding"),
                       ("/World/CrateB/Geo/Body", "a binding inside a native instance")):
        mat, _ = UsdShade.MaterialBindingAPI(stage.GetPrimAtPath(path)).ComputeBoundMaterial()
        check(mat and str(mat.GetPath()) == "/RenderQueueClay/Clay", f"the clay wins over {what} (UsdShade)")

    runner = rq.Runner()
    run_jobs(runner, [job])
    v = job.folder(1)
    pngs = sorted(f for f in os.listdir(v) if f.endswith(".png"))
    check(job.status == "done" and len(pngs) == 10, f"ten greybox PNG frames ({job.status}, {len(pngs)})")
    check(os.path.exists(os.path.join(v, hj.SESSION)) and os.path.exists(os.path.join(v, "usdrecord.log")),
          "session layer and usdrecord.log kept beside the frames")
    m = json.load(open(os.path.join(v, hj.MANIFEST)))
    check(m["renderer"] == "storm" and m["render_settings"] is None and m["storm"]["purpose"] == "proxy",
          "manifest records the Storm render")
    if ff:
        mp4 = os.path.join(v, "kilo-0010_3d_v001.mp4")
        check(job.movie == os.path.basename(mp4) and os.path.getsize(mp4) > 0 and m["movie"] == job.movie,
              f"the MP4 is made with ffmpeg ({job.movie_error or 'ok'})")
        import subprocess
        r = subprocess.run([ff, "-hide_banner", "-i", mp4], capture_output=True, text=True)
        check("24 fps" in r.stderr and "h264" in r.stderr, "the movie is H.264 at the shot's 24 fps")
        def frames_in(path):
            r = subprocess.run([ff, "-hide_banner", "-i", path, "-f", "null", "-"], capture_output=True, text=True)
            hits = re.findall(r"frame=\s*(\d+)", r.stderr)
            return int(hits[-1]) if hits else -1
        check(frames_in(mp4) == 10, f"ten frames in, ten frames out ({frames_in(mp4)})")
        st = hj.Job(s1, None, out, rec, 1001, 1010, step=2, renderer=hj.STORM, storm=opts)
        run_jobs(runner, [st])
        n = frames_in(st.movie_path(st.run_version))
        check(st.status == "done" and n == 10, f"a stepped greybox holds each frame for its step: 5 frames ×2 ({n})")
    else:
        print("  skip  no ffmpeg here, so no movie test")
    nomovie = hj.Job(s1, None, out, rec, 1001, 1002, renderer=hj.STORM,
                     storm=hj.StormOptions(movie=True, ffmpeg="", fps=24))
    run_jobs(runner, [nomovie])
    check(nomovie.status == "done" and nomovie.movie is None and nomovie.movie_error,
          "without ffmpeg the frames are still done, and the manifest says why there's no movie")
    return rec


def test_window(root, husk, ini, shot_png=None, usdrecord=None):
    print("window")
    from PySide6.QtCore import QSettings
    import render_queue as rq
    from PySide6.QtWidgets import QApplication
    if rq.theme:
        rq.theme.apply(QApplication.instance())
        rq.theme.set_app_icon(QApplication.instance(), "render_queue")
        sizes = {s.width() for s in QApplication.instance().windowIcon().availableSizes()}
        check({16, 32, 256} <= sizes, "the app has its icon, small sizes included")
    from PySide6.QtCore import QEventLoop, QTimer

    def wait_for(cond, seconds=20):
        loop = QEventLoop()
        t0 = time.monotonic()
        def poll():
            if cond() or time.monotonic() - t0 > seconds:
                loop.quit()
            else:
                QTimer.singleShot(50, poll)
        QTimer.singleShot(0, poll)
        loop.exec()
        return cond()

    settings = QSettings(ini, QSettings.IniFormat)           # never the user's own saved settings
    slow = rq.read_info
    rq.read_info = lambda path: (time.sleep(0.3), slow(path))[1]   # a shot that takes a moment to compose
    w = rq.Window(os.path.join(root, "content", "alhambra", "shots", "kilo", "kilo-0010.usda"), settings)
    w.husk_combo.setCurrentText(husk)
    w.output_edit.setText(os.path.join(root, "_out"))
    w._output_changed()
    check(w.project_root == root, "opens on a shot file and finds the project")
    check([s.name for s in w.selected_shots()] == ["kilo-0010"], "the shot it was opened on is selected")
    check(w.settings_combo.loading and w.settings_combo.spinner.isVisibleTo(w.settings_combo) and
          not w.settings_combo.isEnabled() and w.settings_combo.currentText() == "Reading the shot…" and
          not w.render_btn.isEnabled(),
          "while the shot is read, the Settings menu turns a spinner and Render waits")
    check(wait_for(lambda: w.settings_combo.count() == 2), "the shot's render settings are listed once it's read")
    check(not w.settings_combo.loading and w.settings_combo.isEnabled() and
          not w.settings_combo.spinner.isVisibleTo(w.settings_combo), "and the spinner goes")
    check(wait_for(lambda: w.reader.get(hj.list_shots(root)[1].path) is not None, 5),
          "the other shots are read ahead, so picking one is instant")
    rq.read_info = slow
    check(w.start_spin.value() == 1001 and w.end_spin.value() == 1010, "frames follow the shot's range")
    i = w.settings_combo.findText("Final")
    w.settings_combo.setCurrentIndex(i)
    check("kilo-0010_3d_v004.####.exr" in w.summary.text() and "kilo-0010_3d_v004" in w.command.toPlainText(),
          "the summary and the command show the next file name")
    check(w.version_combo.itemText(0) == "Next free (v004)" and w.version_combo.currentData() == 0,
          "the version menu offers the next free version first")
    vs = [w.version_combo.itemData(i) for i in range(w.version_combo.count())]
    check(vs == [0, 3, 2, 1] and "Final, 10 frames, done" in w.version_combo.itemText(3),
          f"then the versions on disk, newest first, with what made them ({w.version_combo.itemText(3)})")
    w.version_combo.setCurrentIndex(w.version_combo.findData(2))
    check("v002 already has files" in w.summary.text() and "_v002." in w.command.toPlainText(),
          "picking a version on disk warns that it will be overwritten")
    w.version_combo.setCurrentIndex(0)
    w.step_combo.setCurrentIndex(w.step_combo.findData(2))
    check(" -i 2 " in w.command.toPlainText(), "the step menu renders every 2nd frame")
    w.step_combo.setCurrentIndex(0)
    import render_queue as rq2
    imgs = rq2.theme_images(QApplication.instance(), force=True)
    check(imgs is None or all(os.path.isfile(p) and QImage(p).width() > 0 for p in imgs.values()),
          "where Qt can't read SVG, the theme's ticks and arrows are drawn as PNGs")
    check(not w.form.isRowVisible(w.light) and w.test_btn.isVisibleTo(w), "Karma shows its settings and Test frame")
    w._add(start=False)
    check(len(w.runner.jobs) == 1 and w.table.rowCount() == 1, "Add to queue adds a row, and doesn't start it")
    check(w.table.horizontalHeaderItem(5).text() == "Time" and w.table.cellWidget(0, 6) is not None,
          "the queue has a Time column before Progress")
    check(w.runner.jobs[0].status == "queued" and w.start_btn.isEnabled(), "a queued job can be started")
    w.settings_combo.setCurrentIndex(w.settings_combo.findText("Final"))
    check(w.movie_check.isVisibleTo(w) and w.runner.jobs[0].make_movie and
          "kilo-0010_3d_v004.mp4" in w.summary.text(), "Karma offers the MP4 too, on by default")
    if usdrecord:
        w.usdrecord_combo.setCurrentText(usdrecord)
        w.ffmpeg_combo.setCurrentText("")
        w.renderer.set_value(hj.STORM)
        check(not w.form.isRowVisible(w.settings_combo) and w.form.isRowVisible(w.light) and
              not w.test_btn.isVisibleTo(w) and w.preview.isVisibleTo(w),
              "Greybox shows its own few options and the preview, not the render settings or Test frame")
        check(w.size_combo.currentText() == "1920 × 1080", "sizes read as resolutions from the camera's aspect")
        check("kilo-0010_3d_v004.####.png" in w.summary.text() and "kilo-0010_3d_v004.mp4" in w.summary.text(),
              "the summary names the frames and the movie")
        check("usdrecord" in w.command.toPlainText() and "session.usda" in w.command.toPlainText(),
              "the command is behind its toggle")
        check("ffmpeg" in w.tools_note.text() and "Tools" in w.tools_note.text(),
              "a missing tool shows one line on the left, with a link to Tools")
        check(wait_for(lambda: w.preview.pixmap is not None and not w.preview.pixmap.isNull()),
              f"the greybox preview renders one frame ({w.preview.status.text()})")
        pdir = w.preview.running_job.test_dir
        check("WorkDome" in open(os.path.join(pdir, hj.SESSION)).read() and w.preview.running_job.storm.width == 640,
              "the preview uses the dome work light, small")
        first = w.preview.pixmap
        w.light.set_value("scene")
        check(wait_for(lambda: w.preview.pixmap is not first), "changing the light renders the preview again")
        check("WorkDome" not in open(os.path.join(pdir, hj.SESSION)).read(), "now with the shot's lights")
        w.preview.frame_spin.setValue(1005)
        check(wait_for(lambda: w.preview.running_job.start == 1005 and "1005" in w.preview.status.text()),
              "moving the frame slider renders that frame")
        w._add(start=False)
        check(w.runner.jobs[-1].renderer == hj.STORM and w.table.item(1, 1).text() == "Greybox" and
              w.runner.jobs[-1].storm.width == 1920 and w.runner.jobs[-1].start == 1001,
              "a greybox job is queued at full size and range, not the preview's")
        w.light.set_value("dome")
        for it in w.tree.findItems("kilo-0020", Qt.MatchRecursive):
            it.setSelected(True)
        check(w.render_btn.text() == "Render 2 shots" and not w.version_combo.isEnabled() and
              w.version_combo.currentText() == "Next free for each shot",
              "two shots selected: the button says so, and each takes its next free version")
        for it in w.tree.findItems("kilo-0020", Qt.MatchRecursive):
            it.setSelected(False)
        w.resize(1200, 900)
        w.show()
        w.runner.start()
        check(wait_for(lambda: not w.runner.running and all(j.status != "queued" for j in w.runner.jobs), 60),
              "the window runs its queue")
        heads = [w.log_view.topLevelItem(i).text(0) for i in range(w.log_view.topLevelItemCount())]
        check(len([h for h in heads if "kilo-0010" in h]) == 2 and all("done" in h for h in heads if "kilo" in h),
              f"one log section per job, each with its outcome ({heads})")
        check("s/frame" in w.table.item(0, 5).text(), f"the Time column shows the speed ({w.table.item(0, 5).text()})")
        w.log_view.topLevelItem(0).setExpanded(True)       # for the screenshot: one section open
        wait_for(lambda: False, 0.5)
        if shot_png:
            w.grab().save(shot_png.replace(".png", "_greybox.png"))
        w.renderer.set_value(hj.KARMA)
    w.resize(1200, 900)
    w.show()
    if shot_png:
        w.grab().save(shot_png)
    w.close()
    w.preview.stop()


def test_system_and_log(root, husk):
    print("system and log")
    import system_stats as ss
    import render_queue as rq
    cpu = ss.CpuMeter()
    time.sleep(0.2)
    c = cpu.read()
    check(c is None or 0.0 <= c <= 100.0, f"CPU load reads ({c})")
    mem = ss.memory()
    check(mem is not None and 0 < mem[0] <= mem[1], f"RAM reads ({mem})")
    gpus = ss.parse_nvidia_smi("0, NVIDIA GeForce RTX 4090, 97, 18234, 24564, 71\n1, NVIDIA RTX A4000, [N/A], 512, 16376, [N/A]\n")
    check(len(gpus) == 2 and gpus[0]["load"] == 97 and gpus[0]["vram_total"] == 24564 and gpus[1]["load"] is None,
          "nvidia-smi's CSV is read, [N/A] as nothing")
    panel = rq.SystemPanel()
    panel.show_gpus(gpus)
    check(len(panel.gpu_meters) == 2 and panel.gpu_meters[0][0].text == "97% · 71 °C" and
          panel.gpu_meters[0][1].text == "17.8 / 24 GB", "the panel shows each GPU's load, temperature and VRAM")
    panel.stop()

    s1 = hj.list_shots(root)[0]
    fin = hj.read_render_info(s1.path).get("Final")
    job = hj.Job(s1, fin, os.path.join(root, "_out"), husk, 1001, 1010)
    job.status, job.run_version, job.started_ts = "running", 9, time.time() - 5
    lv = rq.LogView()
    lv.add(job, "$ husk --settings Final ...\nALF_PROGRESS 50%\nKarma: rendering frame 1001\n"
                "Warning: missing texture\nERROR: could not open file")
    sec = lv.sections[id(job)]
    kinds = [sec.child(i).text(1) for i in range(sec.childCount())]
    check(len(kinds) == 4 and not any("ALF_PROGRESS" in k for k in kinds), "progress lines are left out of the log")
    check(sec.child(3).foreground(1).color().name() == rq.ERR.lower() and
          sec.child(2).foreground(1).color().name() == rq.WARN.lower() and sec.child(0).font(1).italic(),
          "errors red, warnings yellow, the command dim")
    check(sec.child(1).text(0).strip() == "5.0 s", "each line has the time since its job started")
    job.frames_written, job.timing, job.status, job.total = 10, {"first_frame": 2.0, "per_frame": 0.21,
                                                                 "elapsed": 4, "left": 0.0}, "done", 4.1
    lv.update_job(job)
    check(not sec.isExpanded() and "0.21 s/frame" in sec.text(0) and "4.1 s in all" in sec.text(0) and " · " in sec.text(0),
          f"a finished job's section folds away, with its speed in its headline ({sec.text(0)})")
    bad = hj.Job(s1, fin, os.path.join(root, "_out"), husk, 1001, 1002)
    bad.status, bad.started_ts = "running", time.time()
    lv.add(bad, "boom")
    bad.status = "failed"
    lv.update_job(bad)
    check(lv.sections[id(bad)].isExpanded(), "a failed job's section stays open")
    lv.message("kilo-0020 has no camera at /World/Cameras/Main.")
    check(lv.messages is not None and lv.messages.childCount() == 1, "messages that belong to no job have their own section")
    text = lv.job_text(sec.child(1))
    check(text.splitlines()[0].startswith("kilo-0010") and "Karma: rendering frame 1001" in text,
          "a section copies as text")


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
        rec = test_storm(root, os.path.join(tmp, "viewenv"))
        test_karma_movie(root, husk)
        test_system_and_log(root, husk)
        test_window(root, husk, os.path.join(tmp, "settings.ini"), os.environ.get("RENDER_QUEUE_SCREENSHOT"), rec)
        if len(sys.argv) > 1:
            test_real(sys.argv[1])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{'FAILED: ' + str(len(FAILED)) if FAILED else 'All passed.'}")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
