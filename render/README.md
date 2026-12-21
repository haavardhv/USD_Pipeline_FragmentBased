# Render queue

Renders fragment-pipeline shots on this machine, one after another, into the output tree: with Karma
through husk, or as a fast greybox (Storm, through usdrecord), with an MP4 at the end of either if you like. What
goes where under `$OUTPUT` is the vault's `Rendering/Render output.md`; what the tool does is
`Rendering/Render queue.md`. This page is how to use it.

## Start it

Run `workbench\setup_viewport.bat` once: the render queue uses the workbench's Python environment, and
the viewport one brings usdrecord and ffmpeg for the greybox, and ffmpeg, OpenColorIO and OpenEXR for movies.
(`setup.bat` is enough for Karma without movies.) If you set it up before the Karma movies came, run it again.
Then double-click `render_queue.bat`, or drop a shot file or the project folder on it.

On first start, check the two fields at the top left. They are remembered.

- **Project**: the project root, the folder with `fragment_types.json` (`S:\2026\Alhambra`). Any folder or
  file inside it works too.
- **Output**: `$OUTPUT`, where frames go. Taken from the `OUTPUT` environment variable if it's set.

The tools are found by themselves: husk in `$HFS`, your Steam libraries
(`steamapps\common\Houdini Indie\bin\husk.exe`) or SideFX installs, newest first; usdrecord and ffmpeg in
the viewport environment (`%LOCALAPPDATA%\EntityComposer\viewenv`) or on PATH. If the one the renderer
needs is missing, a line under the shots says so; **Tools…** is where to pick another.

## Render

1. Pick one or more shots on the left. The right side shows the first one: its file, frame range, whether
   its camera is at `/World/Cameras/Main`, and anything that stops it rendering.
2. Pick the **Renderer**: Karma or Greybox (below).
3. For Karma, pick the **Settings**: the render settings prims the shot sublayers (`/Render/Final`,
   `/Render/Animatic`). Their resolution and products are shown below. Shots are read in the background,
   the picked one first and the rest ahead of time; while a shot is still being read, the Settings menu
   shows a spinner and Render waits.
   **Make an MP4** makes a movie once the frames are done (below). It is remembered separately for Karma and
   the greybox.
4. **Frames** follow the shot's range unless you untick Shot range; the menu beside them renders every
   frame, or every 2nd, 3rd and so on. **Version** is the next free one, or one already on disk (listed
   with what made it) to render into again, one shot at a time.
5. **Advanced** holds the rest: for Karma the engine, and **Skip frames already on disk** to resume a
   version (pick the version, tick this); for both, extra arguments for the renderer.
6. Under the line: the version, its folder and file names, and **Command**, the exact command.
7. **Render** queues the selected shots and starts; with several selected it says how many. **Add to
   queue** queues them without starting. Each shot gets its own range and next free version.

The queue runs one job at a time. **Stop** kills the renderer (or ffmpeg) and pauses the queue, and the
job is marked stopped in its manifest. Double-click a job (or **Open folder**) to open its version folder.
**Time** shows the speed: seconds per frame and the time left while it runs, seconds per frame and the
total when it's done. Hover it for the first frame, which includes loading the scene, on its own. The speed
comes from when each frame's file appeared, so it reads the same for Karma and the greybox.

## Log and system

The **log** has one section per job, headed by the shot, renderer, version, status, frames and speed. The
running job's section is open; a finished one folds itself away, and a failed one stays open. Each line
shows the time since its job started. Errors are red, warnings yellow, the command in italics; husk's
progress lines are left out, since the queue's bar shows them, but they stay in `husk.log` or
`usdrecord.log` beside the frames. Right-click to copy lines or a whole section, or to open the job's log
file. Messages that belong to no job, such as a shot that couldn't be queued, have their own section.

**System**, beside the log, shows CPU, RAM, and for each NVIDIA GPU its load, temperature and VRAM, with the
last minute of each. CPU and RAM need nothing installed; the GPU readings come from `nvidia-smi`, which
NVIDIA's driver installs.

## Movies

**Make an MP4** writes `<shot>_3d_v###.mp4` beside the frames once they are done: H.264 at the shot's frame
rate, each frame held for the step, tagged BT.709 so players show it right. The job shows *encoding* meanwhile,
with its own progress.

- **Greybox:** ffmpeg straight from the PNGs, which are already sRGB.
- **Karma:** `exr_movie.py` reads the first product's EXRs and takes them through OpenColorIO, from the colour
  space the file names (ACEScg when it names none) to the **sRGB display** with the **ACES 2.0 SDR** view,
  tone-mapped rather than clipped, and pipes them into ffmpeg. The config is `$OCIO` when the project keeps
  one in `houdini/ocio/`, otherwise OCIO's built-in ACES studio config. It needs the `opencolorio` and
  `OpenEXR` packages; if they're missing, the log says so and the frames are still done.

The manifest records the movie and the view it was made through. A movie failing never fails the render.

## Greybox

The greybox draws the shot with Storm, the way the workbench viewport does, through the shot's camera, with
every surface the same grey: seconds per frame instead of minutes. It needs no render settings.

- **Light**: the **dome work light** (like Houdini's Dome Light work light: a soft sky with one bright
  patch, so surfaces shade by the way they face, with the shot's lights off) or **the shot's lights**.
- **Size**: the resolution; the height follows the shot camera's aspect.
- **Draw proxies** draws each asset's proxy instead of its render geometry: faster, and an asset without a
  proxy shows only its default geometry.

The **preview** below the options renders one frame through the same usdrecord as the real render, 640 px
wide, and again whenever you change the light, the proxies, the shot or the frame (the slider). What it
shows is what the render will look like. Each preview reopens the shot, so a heavy shot takes a few
seconds; the line under it says how long the last one took.

The grey comes from `session.usda`, written beside the frames: a session layer binding one clay material on
`/World`, stronger than every binding below it. It applies to that render only and changes no file.

## Houdini on Steam

Steam licenses Houdini only for programs it knows belong to Houdini. The render queue starts husk with
`SteamAppId=502570` (Houdini Indie), as Steam does for programs it starts itself.

- Steam must be running and signed in.
- Press **Test frame** first. It renders the shot's first frame into a temporary folder. If the output says
  *No licenses could be found*, husk wasn't licensed. Try again with Houdini closed, since Steam allows one
  Houdini session at a time.

## Tests

```
"%LOCALAPPDATA%\EntityComposer\viewenv\python.exe" render\tests\run_tests.py [S:\2026\Alhambra]
```

The tests build a small project in a temp folder and render it with a fake husk and a fake usdrecord,
offscreen, in a few seconds. When ffmpeg is found they make real MP4s from the fake frames, and when OpenEXR and opencolorio are there
too, a Karma MP4 from real EXRs the fake husk writes. Given a
project root, they also list that project's shots and what each renders with, read-only.

## Files

| File | What it is |
|---|---|
| `render_queue.py` | The window and the job runner (one `QProcess` per job). Where Qt can't read SVG images, it draws the workbench theme's ticks and arrows as PNGs. |
| `exr_movie.py` | A Karma render's MP4: its EXRs through OpenColorIO into ffmpeg. Runs as its own process. |
| `system_stats.py` | CPU and RAM readings without extra packages (psutil when it's there), and reading `nvidia-smi`'s output. |
| `husk_job.py` | Everything else, without Qt: shots, render settings, output paths, the husk, usdrecord and ffmpeg commands, the clay session layer, the manifest. Its constants are the Render output spec as code. |
| `render_queue.bat` | Starts it in the workbench's environment. |
| `tests/run_tests.py` | The tests. |
