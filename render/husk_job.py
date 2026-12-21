"""The render queue's logic, without any GUI: finding shots, reading what a shot renders with, building
the output paths, the husk, usdrecord and ffmpeg commands, and writing the manifest. render_queue.py is
the window on top.

Two renderers: Karma through husk, with the render settings the shot sublayers, and a Storm greybox
through usdrecord, with a clay session layer and no render settings at all.

What goes where under $OUTPUT is the vault's Render output spec. The constants below are that spec as
code: change the spec first, then these.
"""
import datetime
import getpass
import glob
import json
import os
import re
import shlex
import shutil
import math
import socket
import subprocess
import sys

from pxr import Sdf, Usd, UsdGeom, UsdRender

OUTPUT_KIND = "3d"                    # $OUTPUT/<sequence>/<shot>/<kind>/v###/
KARMA, STORM = "karma", "storm"
FRAME_TOKEN = {KARMA: "$F4", STORM: "####"}   # what husk and usdrecord each expand to a 4-digit frame
IMAGE_EXT = {KARMA: "exr", STORM: "png"}     # a greybox is 8-bit sRGB: lossless, so its movie is compressed once
MOVIE_EXT = "mp4"
EXR_MOVIE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exr_movie.py")   # a Karma render's movie
MOVIE_VIEW = {KARMA: "sRGB - Display / ACES SDR view (OCIO)", STORM: "sRGB, as rendered"}
SESSION = "session.usda"              # the clay session layer a Storm render used, kept beside its frames
LOG = {KARMA: "husk.log", STORM: "usdrecord.log"}
CLAY_GREY = 0.5                       # the clay's diffuse colour, linear
LIGHTING = "/World/Lighting"          # where every shot's lights live (World scene graph)
LIGHTS = ("dome", "scene")            # a greybox's light: the dome work light (as Houdini's viewport offers it)
                                      # or the shot's own lights; never usdrecord's camera light
SIZES = (960, 1280, 1920, 2560, 3840) # greybox widths offered; the height follows the camera's aspect
WORKLIGHT = "worklight.hdr"           # the dome work light's texture, kept beside session.usda
# The work light's sky, linear: a plain white dome lights every surface the same whichever way it faces, and
# Storm casts no shadows from a dome, so the image goes flat. A brighter sky above, a dark ground below and
# one soft bright patch up to one side shade surfaces by the way they face instead.
WORK_SKY = (0.35, 0.2, 0.06)          # zenith, horizon, ground
WORK_KEY = (6.0, 45.0, 35.0, 12.0)    # the bright patch: strength, elevation, azimuth, softness (degrees)
WORK_INTENSITY = 1.25
SHOT_CAMERA = "/World/Cameras/Main"   # every shot's one camera (World scene graph)
RENDER_SCOPE = "/Render"
STEAM_APPID = "502570"                # Houdini Indie on Steam
MANIFEST = "manifest.json"
SHOT_NAME = re.compile(r"^([a-z0-9]+)-([0-9]+)$")
VERSION_DIR = re.compile(r"^v(\d{3,})$")


# ------------------------------------------------------------------------------------------- project
def find_project_root(path):
    """The project tree's root: the nearest folder at or above path that holds fragment_types.json."""
    d = os.path.abspath(path if os.path.isdir(path) else os.path.dirname(path))
    while True:
        if os.path.isfile(os.path.join(d, "fragment_types.json")):
            return d
        if os.path.dirname(d) == d:
            raise ValueError(f"No fragment_types.json at or above {path}")
        d = os.path.dirname(d)


class Shot:
    """One shot entity file: content/<project folder>/shots/<sequence>/<sequence>-<shot>.usda."""

    def __init__(self, path, project_root):
        self.path = os.path.abspath(path)
        self.project_root = project_root
        self.name = os.path.splitext(os.path.basename(path))[0]
        self.sequence, self.number = SHOT_NAME.match(self.name).groups()
        parts = os.path.relpath(self.path, os.path.join(project_root, "content")).replace(os.sep, "/").split("/")
        self.folder = parts[0]                         # the project folder under content/
        self.start = self.end = self.fps = None
        self.read_range()

    def read_range(self):
        # Opened anonymously, so a layer kept in memory by an earlier read never hides an edit on disk.
        layer = Sdf.Layer.OpenAsAnonymous(self.path)
        if layer is None:
            return
        pr = layer.pseudoRoot
        self.start = pr.GetInfo("startTimeCode") if pr.HasInfo("startTimeCode") else None
        self.end = pr.GetInfo("endTimeCode") if pr.HasInfo("endTimeCode") else None
        self.fps = pr.GetInfo("timeCodesPerSecond") if pr.HasInfo("timeCodesPerSecond") else None

    @property
    def rel(self):
        return os.path.relpath(self.path, self.project_root).replace(os.sep, "/")


def list_shots(project_root):
    """Every shot in every project folder under content/, sorted by folder, sequence and shot."""
    out = []
    for path in glob.glob(os.path.join(project_root, "content", "*", "shots", "*", "*.usd*")):
        name = os.path.splitext(os.path.basename(path))[0]
        seq_dir = os.path.basename(os.path.dirname(path))
        m = SHOT_NAME.match(name)
        if m and m.group(1) == seq_dir and path.lower().endswith((".usda", ".usdc", ".usd")):
            out.append(Shot(path, project_root))
    out.sort(key=lambda s: (s.folder, s.sequence, s.number))
    return out


# --------------------------------------------------------------------------------------- render info
class Product:
    def __init__(self, path, product_name, var_names):
        self.path = path
        self.name = path.rsplit("/", 1)[-1]
        self.product_name = product_name               # what the fragment itself says; replaced at render
        self.vars = var_names


class Settings:
    def __init__(self, path, resolution, camera, products):
        self.path = path
        self.name = path.rsplit("/", 1)[-1]
        self.resolution = resolution
        self.camera = camera
        self.products = products


class RenderInfo:
    """What a shot can render with: its render settings under /Render and whether its camera is there.
    problems stop every render (no camera); settings_problems only stop a Karma render, since a Storm
    greybox doesn't use render settings."""

    def __init__(self, settings, camera_ok, problems, settings_problems=(), camera_aspect=None):
        self.settings = settings
        self.camera_ok = camera_ok
        self.camera_aspect = camera_aspect             # width / height of the camera's aperture
        self.problems = list(problems)
        self.settings_problems = list(settings_problems)

    def problems_for(self, renderer):
        return self.problems + (self.settings_problems if renderer == KARMA else [])

    def get(self, name):
        return next((s for s in self.settings if s.name == name), None)


def read_render_info(shot_path):
    """Compose only /Render and /World/Cameras, with payloads unloaded, so a heavy set costs nothing."""
    mask = Usd.StagePopulationMask([RENDER_SCOPE, "/World/Cameras"])
    stage = Usd.Stage.OpenMasked(shot_path, mask, Usd.Stage.LoadNone)
    stage.Reload()                                     # pick up files changed since an earlier read
    t = Usd.TimeCode.EarliestTime()                    # Houdini writes values as a sample, not a default
    settings, problems, sproblems = [], [], []
    scope = stage.GetPrimAtPath(RENDER_SCOPE)
    for prim in scope.GetChildren() if scope else []:
        if not prim.IsA(UsdRender.Settings):
            continue
        rs = UsdRender.Settings(prim)
        res = rs.GetResolutionAttr().Get(t)
        cams = [str(p) for p in rs.GetCameraRel().GetForwardedTargets()]
        targets = list(rs.GetProductsRel().GetForwardedTargets())
        if not targets:
            targets = [c.GetPath() for c in prim.GetChildren() if c.IsA(UsdRender.Product)]
        products = []
        for tp in targets:
            pp = stage.GetPrimAtPath(tp)
            if not pp or not pp.IsA(UsdRender.Product):
                sproblems.append(f"{prim.GetPath()}: product {tp} is not a RenderProduct.")
                continue
            rp = UsdRender.Product(pp)
            pname = rp.GetProductNameAttr().Get(t)
            var_names = [str(v).rsplit("/", 1)[-1] for v in rp.GetOrderedVarsRel().GetForwardedTargets()]
            products.append(Product(str(tp), str(pname) if pname else "", var_names))
        if not products:
            sproblems.append(f"{prim.GetPath()} has no render products.")
        if cams and cams[0] != SHOT_CAMERA:
            sproblems.append(f"{prim.GetPath()} renders {cams[0]}, not the shot camera {SHOT_CAMERA}.")
        settings.append(Settings(str(prim.GetPath()), tuple(res) if res else None, cams[0] if cams else None,
                                 products))
    cam = stage.GetPrimAtPath(SHOT_CAMERA)
    camera_ok = bool(cam) and cam.IsA(UsdGeom.Camera)
    aspect = None
    if camera_ok:
        gc = UsdGeom.Camera(cam)
        ha, va = gc.GetHorizontalApertureAttr().Get(t), gc.GetVerticalApertureAttr().Get(t)
        aspect = (ha / va) if ha and va else None
    if not camera_ok:
        problems.append(f"No camera at {SHOT_CAMERA}: pick the shot's camera in the workbench.")
    if not settings:
        sproblems.append("No render settings under /Render: sublayer a render fragment into the shot or its set, "
                         "or render a Storm greybox, which needs none.")
    del stage
    return RenderInfo(settings, camera_ok, problems, sproblems, aspect)


def height_for(width, aspect):
    """The image height for a width, as usdrecord works it out from the camera's aspect, rounded to even."""
    return int(round(width / aspect / 2.0)) * 2 if aspect else None


def pascal_to_token(name):
    """Final → final, AnimaticLow → animatic-low: a prim name back to a filename token."""
    words = re.findall(r"[A-Z]+(?=[A-Z][a-z]|[0-9]|$)|[A-Z]?[a-z]+|[0-9]+", name)
    return "-".join(w.lower() for w in words) or name.lower()


# ------------------------------------------------------------------------------------------- output
def shot_output_dir(output_root, shot):
    return os.path.join(output_root, shot.sequence, shot.name, OUTPUT_KIND)


def version_dir(output_root, shot, version):
    return os.path.join(shot_output_dir(output_root, shot), f"v{version:03d}")


def existing_versions(output_root, shot):
    d = shot_output_dir(output_root, shot)
    found = []
    for n in os.listdir(d) if os.path.isdir(d) else []:
        m = VERSION_DIR.match(n)
        if m and os.path.isdir(os.path.join(d, n)):
            found.append(int(m.group(1)))
    return sorted(found)


def next_version(output_root, shot):
    v = existing_versions(output_root, shot)
    return (v[-1] + 1) if v else 1


def image_names(shot, settings, version, renderer=KARMA):
    """One filename per product: <shot>_3d[_<product>]_v###.<frame>.<ext>. The render settings stay out of
    the name (the manifest says which were used), and the product token only appears when the settings have
    more than one product. A greybox is one file, told from a Karma render by its extension."""
    frame, ext = FRAME_TOKEN[renderer], IMAGE_EXT[renderer]
    if renderer == STORM:
        return [f"{shot.name}_{OUTPUT_KIND}_v{version:03d}.{frame}.{ext}"]
    many = len(settings.products) > 1
    names = []
    for p in settings.products:
        tokens = [shot.name, OUTPUT_KIND]
        if many:
            tokens.append(pascal_to_token(p.name))
        tokens.append(f"v{version:03d}")
        names.append("_".join(tokens) + f".{frame}.{ext}")
    return names


def frame_files(folder, image_name):
    """Frames of one product already on disk, as {frame: path}."""
    token = next(t for t in FRAME_TOKEN.values() if f".{t}." in image_name)
    prefix, _, ext = image_name.partition(f".{token}.")
    pat = re.compile(re.escape(prefix) + r"\.(-?\d+)\." + re.escape(ext) + "$")
    out = {}
    for n in os.listdir(folder) if os.path.isdir(folder) else []:
        m = pat.match(n)
        if m:
            out[int(m.group(1))] = os.path.join(folder, n)
    return out


# --------------------------------------------------------------------------------------------- husk
def steam_libraries():
    """Steam library folders on this machine, from Steam's own libraryfolders.vdf."""
    roots = []
    for base in (os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                 os.environ.get("ProgramFiles", r"C:\Program Files")):
        steam = os.path.join(base, "Steam")
        if os.path.isdir(steam):
            roots.append(steam)
            vdf = os.path.join(steam, "steamapps", "libraryfolders.vdf")
            try:
                with open(vdf, encoding="utf-8", errors="replace") as f:
                    for m in re.finditer(r'"path"\s+"([^"]+)"', f.read()):
                        roots.append(m.group(1).replace("\\\\", "\\"))
            except OSError:
                pass
    seen, out = set(), []
    for r in roots:
        k = os.path.normcase(os.path.abspath(r))
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out


def find_husk():
    """Every husk this machine seems to have, the likeliest first: $HFS, Steam, SideFX installs, PATH."""
    exe = "husk.exe" if os.name == "nt" else "husk"
    found = []
    if os.environ.get("HFS"):
        found.append(os.path.join(os.environ["HFS"], "bin", exe))
    for lib in steam_libraries():
        found.append(os.path.join(lib, "steamapps", "common", "Houdini Indie", "bin", exe))
    sidefx = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Side Effects Software")
    installs = glob.glob(os.path.join(sidefx, "Houdini *", "bin", exe))

    def build(p):
        m = re.search(r"Houdini (\d+)\.(\d+)\.(\d+)", p)
        return tuple(int(x) for x in m.groups()) if m else (0,)
    found += sorted(installs, key=build, reverse=True)
    if shutil.which(exe):
        found.append(shutil.which(exe))
    seen, out = set(), []
    for p in found:
        k = os.path.normcase(os.path.abspath(p))
        if k not in seen and os.path.isfile(p):
            seen.add(k)
            out.append(p)
    return out


def is_steam(husk_path):
    return "steamapps" in husk_path.replace("\\", "/").lower()


def _env_roots():
    """Python environments that may hold OpenUSD's imaging tools: this one, then the workbench's."""
    roots = [os.path.dirname(os.path.abspath(os.path.realpath(__import__("sys").executable)))]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        roots.append(os.path.join(local, "EntityComposer", "viewenv"))
    out = []
    for r in roots:
        if os.path.basename(r).lower() in ("scripts", "bin"):
            r = os.path.dirname(r)
        if r not in out:
            out.append(r)
    return out


def find_usdrecord():
    """usdrecord, OpenUSD's command-line Storm renderer, from an environment built with imaging."""
    found = []
    for root in _env_roots():
        for sub in ("Scripts", os.path.join("Library", "bin"), "bin"):
            for name in ("usdrecord", "usdrecord.py", "usdrecord.exe", "usdrecord.cmd", "usdrecord.bat"):
                found.append(os.path.join(root, sub, name))
    if shutil.which("usdrecord"):
        found.append(shutil.which("usdrecord"))
    seen, out = set(), []
    for p in found:
        k = os.path.normcase(os.path.abspath(p))
        if k not in seen and os.path.isfile(p):
            seen.add(k)
            out.append(p)
    return out


def console_python():
    """This Python, as python.exe when we run as pythonw.exe, so its child prints to a pipe."""
    exe = sys.executable
    d, name = os.path.split(exe)
    if name.lower().startswith("pythonw"):
        alt = os.path.join(d, name[:6] + name[7:])
        if os.path.isfile(alt):
            return alt
    return exe


def find_ffmpeg():
    """ffmpeg, from PATH or an environment beside usdrecord (setup_viewport.bat installs it)."""
    exe = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    found = [shutil.which(exe)] if shutil.which(exe) else []
    for root in _env_roots():
        for sub in (os.path.join("Library", "bin"), "Scripts", "bin"):
            found.append(os.path.join(root, sub, exe))
    try:
        import imageio_ffmpeg                          # noqa: PLC0415
        found.append(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:                                  # noqa: BLE001
        pass
    seen, out = set(), []
    for p in found:
        k = os.path.normcase(os.path.abspath(p))
        if k not in seen and os.path.isfile(p):
            seen.add(k)
            out.append(p)
    return out


def usdrecord_script(path):
    """The Python script behind a usdrecord launcher. conda's usdrecord.cmd runs whatever python is first on
    PATH, which may be another Python without OpenUSD's imaging, so the script next to it is run instead."""
    base, ext = os.path.splitext(path)
    if ext.lower() in (".cmd", ".bat", ".exe"):
        for cand in (base, base + ".py", os.path.join(os.path.dirname(path), "usdrecord-script.py")):
            if os.path.isfile(cand):
                return cand
    return path


def usdrecord_command(path, args):
    """(program, arguments) that run usdrecord: its script in its own environment's Python, never through
    conda's usdrecord.cmd, which would pick up the first python on PATH."""
    script = usdrecord_script(path)
    if os.path.splitext(script)[1].lower() not in (".exe", ".cmd", ".bat"):
        return python_for(script), [script] + list(args)
    return script, list(args)


def python_env(base_env, python):
    """The environment a Python of a conda or venv environment needs, as its activation would set it: its
    own folders first on PATH, so OpenUSD finds its DLLs, and nothing that could load another Python's
    packages (PYTHONPATH, PYTHONHOME, the user site-packages that every Python 3.12 shares)."""
    env = {k: v for k, v in base_env.items() if k.upper() not in ("PYTHONPATH", "PYTHONHOME")}
    root = os.path.dirname(os.path.abspath(python))
    if os.path.basename(root).lower() in ("bin", "scripts"):
        root = os.path.dirname(root)
    dirs = [root, os.path.join(root, "Library", "mingw-w64", "bin"), os.path.join(root, "Library", "usr", "bin"),
            os.path.join(root, "Library", "bin"), os.path.join(root, "Scripts"), os.path.join(root, "bin")]
    dirs = [d for d in dirs if os.path.isdir(d)]
    key = next((k for k in env if k.upper() == "PATH"), "PATH")
    env[key] = os.pathsep.join(dirs + ([env[key]] if env.get(key) else []))
    env["PYTHONNOUSERSITE"] = "1"
    return env


def python_for(script):
    """The Python that should run a script without an .exe: the one of the environment it sits in."""
    sys = __import__("sys")
    d = os.path.dirname(os.path.abspath(script))
    for _ in range(3):
        for cand in ("python.exe", os.path.join("bin", "python3"), os.path.join("bin", "python")):
            p = os.path.join(d, cand)
            if os.path.isfile(p):
                return p
        d = os.path.dirname(d)
    exe = sys.executable
    if os.path.basename(exe).lower() == "pythonw.exe":
        exe = os.path.join(os.path.dirname(exe), "python.exe")
    return exe


def project_ocio(project_root):
    """The project's own OCIO config, if it keeps one in houdini/ocio/."""
    for name in ("config.ocio",):
        p = os.path.join(project_root, "houdini", "ocio", name)
        if os.path.isfile(p):
            return p
    hits = glob.glob(os.path.join(project_root, "houdini", "ocio", "*.ocio"))
    return hits[0] if hits else None


def husk_env(base_env, husk_path, project_root, output_root, ocio):
    """The environment husk runs in. A Steam husk gets the app id Steam gives the programs it starts
    itself, so Steam can licence it; nothing else changes."""
    env = dict(base_env)
    env["PROJECT"] = project_root
    env["OUTPUT"] = output_root
    if ocio:
        env["OCIO"] = ocio
    if is_steam(husk_path):
        env["SteamAppId"] = STEAM_APPID
        env["SteamGameId"] = STEAM_APPID
    return env


def svn_revision(project_root):
    """svnversion's answer for the project checkout (1234, 1234M, 1200:1234), or None without svn."""
    exe = shutil.which("svnversion")
    if not exe:
        return None
    try:
        r = subprocess.run([exe, "-n", project_root], capture_output=True, text=True, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out = r.stdout.strip()
        return out if r.returncode == 0 and out and "Unversioned" not in out else None
    except (OSError, subprocess.SubprocessError):
        return None


# ---------------------------------------------------------------------------------------------- job
class StormOptions:
    """How a Storm greybox renders: which geometry, which light, how big, and whether to make a movie."""

    def __init__(self, purpose="render", light="dome", width=1920, complexity="low", movie=True,
                 ffmpeg="", fps=24.0):
        self.purpose = purpose                         # proxy or render: the geometry drawn besides default
        self.light = light if light in LIGHTS else "dome"
        self.width = int(width)
        self.complexity = complexity
        self.movie = movie
        self.ffmpeg = ffmpeg
        self.fps = float(fps or 24.0)

    def as_dict(self):
        return {"purpose": self.purpose, "light": self.light, "width": self.width,
                "complexity": self.complexity, "movie": self.movie, "fps": self.fps}


class Job:
    """One render: one shot, one renderer (Karma with a render settings prim, or a Storm greybox), one frame
    range, one version folder."""

    def __init__(self, shot, settings, output_root, exe, start, end, step=1, version=None, engine="",
                 skip_existing=False, extra_args="", renderer=KARMA, storm=None, movie=False, ffmpeg=""):
        self.shot = shot
        self.settings = settings                       # None for a Storm greybox
        self.output_root = output_root
        self.exe = exe                                 # husk, or usdrecord
        self.renderer = renderer
        self.storm = storm or (StormOptions(fps=shot.fps) if renderer == STORM else None)
        self.start, self.end, self.step = int(start), int(end), max(1, int(step))
        self.version = version                         # None: the next free one, taken when the job starts
        self.engine = engine
        self.skip_existing = skip_existing and renderer == KARMA
        self.extra_args = extra_args
        self.status = "queued"
        self.progress = 0
        self.frames_written = 0
        self.exit_code = None
        self.started = self.finished = None
        self.svn = None
        self.ocio = None
        self.test_dir = None                           # a test frame renders here, outside $OUTPUT
        self.run_version = None
        self.make_movie = movie                        # Karma: an MP4 once the frames are done (Storm: storm.movie)
        self.karma_ffmpeg = ffmpeg
        self.movie = None                              # the movie's file name, once made
        self.movie_error = None
        self.started_ts = None                         # time.time() when the renderer started
        self.timing = None                             # on_disk()'s timing, as last polled
        self.total = None                              # seconds from start to finish, once finished

    @property
    def is_test(self):
        return self.test_dir is not None

    @property
    def label(self):
        return "Greybox" if self.renderer == STORM else self.settings.name

    @property
    def wants_movie(self):
        wanted = self.storm.movie if self.renderer == STORM else self.make_movie
        return bool(wanted) and not self.is_test

    @property
    def ffmpeg(self):
        return self.storm.ffmpeg if self.renderer == STORM else self.karma_ffmpeg

    @property
    def fps(self):
        return self.storm.fps if self.renderer == STORM else float(self.shot.fps or 24.0)

    @property
    def log_name(self):
        return LOG[self.renderer]

    @property
    def count(self):
        return (self.end - self.start) // self.step + 1

    @property
    def frames(self):
        return list(range(self.start, self.end + 1, self.step))

    def resolved_version(self):
        return self.version if self.version is not None else next_version(self.output_root, self.shot)

    def folder(self, version=None):
        if self.test_dir:
            return self.test_dir
        return version_dir(self.output_root, self.shot, version or self.resolved_version())

    def names(self, version=None):
        return image_names(self.shot, self.settings, version or self.resolved_version(), self.renderer)

    def outputs(self, version=None):
        v = version or self.resolved_version()
        d = self.folder(v).replace("\\", "/")
        return [f"{d}/{n}" for n in self.names(v)]

    def session_path(self, version=None):
        return os.path.join(self.folder(version), SESSION)

    def movie_path(self, version=None):
        v = version or self.resolved_version()
        return os.path.join(self.folder(v), f"{self.shot.name}_{OUTPUT_KIND}_v{v:03d}.{MOVIE_EXT}")

    def args(self, version=None):
        if self.renderer == STORM:
            return self._storm_args(version)
        a = ["--settings", self.settings.name,
             "-f", str(self.start), "-n", str(self.count), "-i", str(self.step),
             "-o", ",".join(self.outputs(version)),
             "--make-output-path", "-V", "2a"]
        if self.engine:
            a += ["--engine", self.engine]
        if self.skip_existing:
            a.append("--skip-existing-frames")
        if self.extra_args.strip():
            a += split_args(self.extra_args)
        a.append(self.shot.path.replace("\\", "/"))
        return a

    def _storm_args(self, version):
        o = self.storm
        frames = f"{self.start}:{self.end}" + (f"x{self.step}" if self.step > 1 else "")
        a = ["--camera", SHOT_CAMERA, "--frames", frames,
             "--purposes", o.purpose, "--complexity", o.complexity, "--imageWidth", str(o.width),
             "--colorCorrectionMode", "sRGB",
             "--sessionLayer", self.session_path(version).replace("\\", "/"), "--disableCameraLight"]
        if self.extra_args.strip():
            a += split_args(self.extra_args)
        a += [self.shot.path.replace("\\", "/"), self.outputs(version)[0]]
        return a

    def program(self, version=None):
        """(program, arguments): usdrecord runs as a script in its own environment's Python, never through
        conda's usdrecord.cmd, which would pick up the first python on PATH."""
        args = self.args(version)
        if self.renderer == STORM:
            return usdrecord_command(self.exe, args)
        return self.exe, args

    def environment(self, base_env, version=None):
        """The environment the renderer runs in."""
        env = husk_env(base_env, self.exe, self.shot.project_root, self.output_root, self.ocio)
        prog = self.program(version)[0]
        if self.renderer == STORM and os.path.basename(prog).lower().startswith("python"):
            env = python_env(env, prog)
        return env

    def command_line(self, version=None):
        prog, args = self.program(version)
        return subprocess.list2cmdline([prog] + args)

    def write_session(self, version):
        """The clay: one grey UsdPreviewSurface bound on /World, stronger than every binding below it. Lit by
        the dome work light, /World/Lighting is switched off too, and the dome gets its sky beside the layer. It is a session layer, so it belongs to this render alone and no
        published file changes."""
        folder = self.folder(version)
        os.makedirs(folder, exist_ok=True)
        light = self.storm.light
        if light == "dome":
            write_worklight_hdr(os.path.join(folder, WORKLIGHT))
        with open(self.session_path(version), "w", encoding="utf-8") as f:
            f.write(clay_session_layer(scene_lights=light == "scene", dome=light == "dome"))

    def movie_command(self, version, list_path, frame_count):
        """The movie's command. A greybox: ffmpeg reading its PNGs through a concat list, so a stepped range
        plays at the right speed; frame_count frames go out, each rendered frame held for its step. A Karma
        render: exr_movie.py, which takes its EXRs through OpenColorIO into ffmpeg."""
        if self.renderer == KARMA:
            return [console_python(), EXR_MOVIE, "--ffmpeg", self.ffmpeg, "--frames", list_path,
                    "--out", self.movie_path(version), "--fps", f"{self.fps:g}", "--hold", str(self.step),
                    "--config", self.ocio or ""]
        return [self.ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-f", "concat", "-safe", "0", "-i", list_path,
                "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2,format=yuv420p", "-r", f"{self.fps:g}",
                "-frames:v", str(frame_count),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-movflags", "+faststart",
                self.movie_path(version)]

    def write_concat(self, version, list_path):
        """The frames on disk, in order: for a greybox an ffmpeg concat list, each frame held for its step;
        for Karma one path a line, the first product's frames. Returns how many there are."""
        done = frame_files(self.folder(version), self.names(version)[0])
        frames = [done[f] for f in self.frames if f in done]
        if self.renderer == KARMA:
            with open(list_path, "w", encoding="utf-8") as f:
                f.write("".join(p + "\n" for p in frames))
            return len(frames)
        hold = self.step / self.fps
        with open(list_path, "w", encoding="utf-8") as f:
            f.write("ffconcat version 1.0\n")
            for p in frames:
                q = p.replace("\\", "/").replace("'", "'\\''")
                f.write(f"file '{q}'\nduration {hold:.6f}\n")
            if frames:                                 # ffmpeg drops the last duration without a repeat;
                q = frames[-1].replace("\\", "/").replace("'", "'\\''")   # -frames:v trims the extra one
                f.write(f"file '{q}'\n")
        return len(frames)

    def manifest(self, version):
        s = self.settings
        m = {
            "manifest": 1,
            "kind": OUTPUT_KIND,
            "status": self.status,
            "renderer": self.renderer,
            "shot": self.shot.name,
            "sequence": self.shot.sequence,
            "version": f"v{version:03d}",
            "usd_file": self.shot.rel,
            "project_root": self.shot.project_root.replace("\\", "/"),
            "svn_revision": self.svn,
            "render_settings": s.path if s else None,
            "camera": (s.camera if s else SHOT_CAMERA),
            "resolution": list(s.resolution) if s and s.resolution else None,
            "products": ([{"prim": p.path, "file": os.path.basename(o), "vars": p.vars}
                          for p, o in zip(s.products, self.outputs(version))] if s else
                         [{"prim": None, "file": os.path.basename(self.outputs(version)[0]), "vars": []}]),
            "frames": {"start": self.start, "end": self.end, "step": self.step},
            "frames_written": self.frames_written,
            "command": {"program": self.program(version)[0].replace("\\", "/"), "args": self.program(version)[1]},
            "engine": self.engine or None,
            "ocio": self.ocio.replace("\\", "/") if self.ocio else None,
            "user": getpass.getuser(),
            "machine": socket.gethostname(),
            "started": self.started,
            "finished": self.finished,
            "exit_code": self.exit_code,
            "timing": self.timing_record(),
        }
        if self.renderer == STORM:
            m["storm"] = dict(self.storm.as_dict(), session_layer=SESSION)
        if self.renderer == STORM or self.make_movie:
            m["movie"] = self.movie
            m["movie_view"] = MOVIE_VIEW[self.renderer] if self.movie else None
            if self.movie_error:
                m["movie_error"] = self.movie_error
        return m

    def timing_record(self):
        """Seconds: the first frame (with the scene's loading), each frame after it on average, and the whole
        render from start to finish (the movie included)."""
        if not self.timing:
            return None
        t = {"first_frame_seconds": self.timing["first_frame"], "seconds_per_frame": self.timing["per_frame"]}
        if self.total is not None:
            t["total_seconds"] = self.total
        return t

    def write_manifest(self, version):
        folder = self.folder(version)
        os.makedirs(folder, exist_ok=True)
        tmp = os.path.join(folder, MANIFEST + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.manifest(version), f, indent=2)
        os.replace(tmp, os.path.join(folder, MANIFEST))

    def count_written(self, version):
        return self.on_disk(version)[0]

    def on_disk(self, version):
        """(frames written, timing) from the first product's frames on disk. Timing comes from the frames' own
        file times, so it reads the same for husk and usdrecord: the first frame (from the job's start, so it
        includes loading the scene), then the steady seconds per frame between the first and the newest, and
        the time left at that pace. None until there is a frame."""
        names = self.names(version)
        if not names:
            return 0, None
        done = frame_files(self.folder(version), names[0])
        times = []
        for f in self.frames:
            if f in done:
                try:
                    times.append(os.path.getmtime(done[f]))
                except OSError:
                    pass
        n = len(times)
        if not n or self.started_ts is None:
            return n, None
        times.sort()
        first = max(0.0, times[0] - self.started_ts)
        per = (times[-1] - times[0]) / (n - 1) if n > 1 else None
        left = per * (self.count - n) if per is not None and n < self.count else (0.0 if n >= self.count else None)
        return n, {"first_frame": round(first, 3), "per_frame": round(per, 3) if per is not None else None,
                   "elapsed": round(times[-1] - self.started_ts, 3), "left": round(left, 1) if left is not None else None}


def worklight_radiance(elevation, azimuth):
    """The work light's sky in one direction (degrees), linear."""
    zen, hor, ground = WORK_SKY
    strength, ke, ka, soft = WORK_KEY
    e, a = math.radians(elevation), math.radians(azimuth)
    sky = hor + (zen - hor) * math.sin(e) if e > 0 else ground
    d = (math.cos(e) * math.sin(a), math.sin(e), math.cos(e) * math.cos(a))
    ke, ka = math.radians(ke), math.radians(ka)
    k = (math.cos(ke) * math.sin(ka), math.sin(ke), math.cos(ke) * math.cos(ka))
    ang = math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(d, k)))))
    return sky + strength * math.exp(-(ang / math.radians(soft)) ** 2)


def write_worklight_hdr(path, width=256, height=128):
    """The work light's sky as a latitude-longitude Radiance .hdr (linear, uncompressed), top row the zenith."""
    out = bytearray(f"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y {height} +X {width}\n".encode("ascii"))
    for y in range(height):
        elevation = 90.0 - (y + 0.5) * 180.0 / height
        for x in range(width):
            v = worklight_radiance(elevation, (x + 0.5) * 360.0 / width - 180.0)
            if v < 1e-32:
                out += b"\0\0\0\0"
                continue
            m, ex = math.frexp(v)
            c = int(m * 256.0)
            out += bytes((c, c, c, ex + 128))
    with open(path, "wb") as f:
        f.write(bytes(out))


def clay_session_layer(scene_lights=True, dome=False):
    g = CLAY_GREY
    work_dome = f'''
    def DomeLight "WorkDome"
    {{
        asset inputs:texture:file = @./{WORKLIGHT}@
        float inputs:intensity = {WORK_INTENSITY}
        color3f inputs:color = (1, 1, 1)
    }}
''' if dome else ""
    lights_off = "" if scene_lights else f'''
    over "{LIGHTING.rsplit("/", 1)[-1]}" (
        active = false
    )
    {{
    }}
'''
    return f'''#usda 1.0
(
    doc = "Render queue clay: every surface grey, for a Storm greybox. Used for this render only."
)

def Scope "RenderQueueClay"
{{{work_dome}
    def Material "Clay"
    {{
        token outputs:surface.connect = </RenderQueueClay/Clay/Surface.outputs:surface>

        def Shader "Surface"
        {{
            uniform token info:id = "UsdPreviewSurface"
            color3f inputs:diffuseColor = ({g}, {g}, {g})
            float inputs:roughness = 0.6
            float inputs:metallic = 0
            token outputs:surface
        }}
    }}
}}

over "World" (
    prepend apiSchemas = ["MaterialBindingAPI"]
)
{{
    rel material:binding = </RenderQueueClay/Clay> (
        bindMaterialAs = "strongerThanDescendants"
    )
{lights_off}}}
'''


def split_args(text):
    """Extra husk arguments typed by hand, split like a command line on this system."""
    if os.name == "nt":
        return [a[1:-1] if len(a) > 1 and a[0] == a[-1] == '"' else a for a in shlex.split(text, posix=False)]
    return shlex.split(text)


def duration(seconds):
    """1:05, 12:30, 1:02:03 or 0.4 s: a duration as people read it."""
    if seconds is None:
        return ""
    if seconds < 10:
        return f"{seconds:.1f} s"
    s = int(round(seconds))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


ALF = re.compile(r"ALF_PROGRESS\s+(\d+)\s*%")


def parse_progress(line):
    m = ALF.search(line)
    return int(m.group(1)) if m else None
