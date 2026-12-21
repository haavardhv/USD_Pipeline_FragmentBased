"""An MP4 from a Karma render's EXR frames, through OpenColorIO, the way a viewer would show them.

Each frame's beauty goes from its colour space (what the EXR says it is, or ACEScg, as the Colour
configuration spec says renders are) to the sRGB display through the ACES SDR view, tone-mapped rather than
clipped, and is piped into ffmpeg as 8-bit RGB. ffmpeg writes H.264 tagged as BT.709 / sRGB, so players
show it as it was meant.

The render queue runs this in its own Python once a Karma job's frames are done; it needs the opencolorio and
OpenEXR packages (workbench\\setup_viewport.bat installs them).

    python exr_movie.py --ffmpeg FFMPEG --frames LIST --out MOVIE.mp4 [--fps 24] [--hold 1] [--config CFG]

LIST holds one EXR path per line, in order; --hold repeats each frame, so a stepped range plays at speed.
"""
import argparse
import os
import subprocess
import sys

BUILTIN_CONFIG = "ocio://studio-config-latest"
DISPLAY = "sRGB - Display"
# The ACES SDR view, newest first: ACES 2.0 in OCIO 2.4's configs and later, ACES 1.0 before that.
VIEWS = ("ACES 2.0 - SDR 100 nits (Rec.709)", "ACES 1.0 - SDR Video")
RENDER_SPACE = "ACEScg"               # what a render is when its file doesn't say (Colour configuration spec)
SPACE_KEYS = ("colorInteropID", "colorspace", "oiio:ColorSpace", "ColorSpace")
BEAUTY = ("", "beauty", "C", "Ci", "rgba", "RGBA")   # layer names a beauty goes by, best first
PROGRESS = "ALF_PROGRESS {}%"         # the render queue reads this line, as it reads husk's


def pick_view(config, display):
    views = list(config.getViews(display))
    for v in VIEWS:
        if v in views:
            return v
    return next((v for v in views if "SDR" in v), config.getDefaultView(display))


def pick_display(config):
    displays = list(config.getDisplays())
    return DISPLAY if DISPLAY in displays else config.getDefaultDisplay()


def file_space(header, config):
    """The colour space the file says it holds, when the config knows it."""
    for k in SPACE_KEYS:
        v = header.get(k)
        if isinstance(v, bytes):
            v = v.decode("utf-8", "replace")
        if isinstance(v, str) and v and config.getColorSpace(v) is not None:
            return config.getColorSpace(v).getName()
    return None


def beauty_rgb(channels):
    """(name, H×W×3 float32) for the beauty: plain RGB(A) first, then a layer named like a beauty."""
    import numpy as np                                 # noqa: PLC0415
    groups = {}
    for name, ch in channels.items():
        layer, _, comp = name.rpartition(".")
        pixels = ch.pixels
        if pixels.ndim == 3:                           # OpenEXR grouped R, G, B (and A) already
            groups[layer if comp.upper() in ("RGB", "RGBA") else name] = pixels[..., :3]
        else:
            groups.setdefault(layer, {})
            if isinstance(groups[layer], dict):
                groups[layer][comp.upper()] = pixels
    for layer in BEAUTY + tuple(sorted(groups)):
        g = groups.get(layer)
        if g is None:
            continue
        if isinstance(g, dict):
            if not all(c in g for c in "RGB"):
                continue
            g = np.stack([g["R"], g["G"], g["B"]], axis=-1)
        return layer or "RGB", np.ascontiguousarray(g, dtype=np.float32)
    raise ValueError(f"no RGB channels (found {', '.join(sorted(channels))})")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ffmpeg", required=True)
    ap.add_argument("--frames", required=True, help="a text file with one EXR path per line")
    ap.add_argument("--out", required=True)
    ap.add_argument("--fps", type=float, default=24.0)
    ap.add_argument("--hold", type=int, default=1, help="how many times each frame is shown")
    ap.add_argument("--config", default="", help="an OCIO config; the built-in ACES studio config if empty")
    a = ap.parse_args(argv)

    try:
        import numpy as np                             # noqa: PLC0415
        import OpenEXR                                 # noqa: PLC0415
        import PyOpenColorIO as ocio                   # noqa: PLC0415
    except ImportError as e:
        print(f"error: {e.name or e} is missing: run workbench\\setup_viewport.bat again to add it.")
        return 2

    with open(a.frames, encoding="utf-8") as f:
        frames = [line.strip() for line in f if line.strip()]
    if not frames:
        print("error: no frames to make a movie from.")
        return 2

    try:
        config = ocio.Config.CreateFromFile(a.config) if a.config else ocio.Config.CreateFromFile(BUILTIN_CONFIG)
    except Exception as e:                             # noqa: BLE001
        print(f"warning: could not read the OCIO config {a.config} ({e}); using the built-in ACES config.")
        config = ocio.Config.CreateFromFile(BUILTIN_CONFIG)
    display = pick_display(config)
    view = pick_view(config, display)

    first = OpenEXR.File(frames[0])
    header = first.header()
    src = file_space(header, config) or (RENDER_SPACE if config.getColorSpace(RENDER_SPACE) else
                                         config.getColorSpace("scene_linear").getName())
    layer, img = beauty_rgb(first.channels())
    h, w = img.shape[:2]
    print(f"Movie: {len(frames)} frames, {w} × {h}, {layer} from {src} to {display} / {view}"
          f" ({config.getName() or a.config or BUILTIN_CONFIG})")
    sys.stdout.flush()
    proc = config.getProcessor(ocio.DisplayViewTransform(src=src, display=display, view=view)).getDefaultCPUProcessor()

    cmd = [a.ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", f"{a.fps:g}", "-i", "-",
           "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-movflags", "+faststart",
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "iec61966-2-1",
           "-color_range", "tv", a.out]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    last = -1
    try:
        for i, path in enumerate(frames):
            if i:
                _, img = beauty_rgb(OpenEXR.File(path).channels())
                if img.shape[:2] != (h, w):
                    raise ValueError(f"{os.path.basename(path)} is {img.shape[1]} × {img.shape[0]}, "
                                     f"not {w} × {h} like the first frame")
            img = np.nan_to_num(img, nan=0.0, posinf=65504.0, neginf=0.0)
            proc.applyRGB(img)
            rgb = (np.clip(img, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8).tobytes()
            for _ in range(max(1, a.hold)):
                enc.stdin.write(rgb)
            pct = int(100 * (i + 1) / len(frames))
            if pct // 10 != last // 10:
                print(PROGRESS.format(pct))
                sys.stdout.flush()
                last = pct
    except (OSError, ValueError) as e:
        print(f"error: {e}")
        enc.stdin.close()
        enc.wait()
        return 1
    enc.stdin.close()
    return enc.wait()


if __name__ == "__main__":
    sys.exit(main())
