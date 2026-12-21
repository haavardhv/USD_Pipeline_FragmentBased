# Render queue

Renders fragment-pipeline shots on this machine, one after another, into the output tree: with Karma
through husk, or as a fast greybox (Storm, through usdrecord), with an MP4 at the end if you like. What
goes where under `$OUTPUT` is the vault's `Rendering/Render output.md`; what the tool does is
`Rendering/Render queue.md`. This page is how to use it.

## Start it

Run `workbench\setup_viewport.bat` once: the render queue uses the workbench's Python environment, and
the viewport one brings usdrecord and ffmpeg for the greybox. (`setup.bat` is enough for Karma alone.)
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
   `/Render/Animatic`). Their resolution and products are shown below.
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
The renderer's output shows in the log while it runs and is kept as `husk.log` or `usdrecord.log` beside
the frames.

## Greybox

The greybox draws the shot with Storm, the way the workbench viewport does, through the shot's camera, with
every surface the same grey: seconds per frame instead of minutes. It needs no render settings.

- **Light**: the **dome work light** (like Houdini's Dome Light work light: a soft sky with one bright
  patch, so surfaces shade by the way they face, with the shot's lights off) or **the shot's lights**.
- **Size**: the resolution; the height follows the shot camera's aspect.
- **Draw proxies** draws each asset's proxy instead of its render geometry: faster, and an asset without a
  proxy shows only its default geometry.
- **Make an MP4** runs ffmpeg once the frames are done: H.264 at the shot's frame rate, beside the frames.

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
offscreen, in a few seconds. When ffmpeg is found they make real MP4s from the fake frames. Given a
project root, they also list that project's shots and what each renders with, read-only.

## Files

| File | What it is |
|---|---|
| `render_queue.py` | The window and the job runner (one `QProcess` per job). Where Qt can't read SVG images, it draws the workbench theme's ticks and arrows as PNGs. |
| `husk_job.py` | Everything else, without Qt: shots, render settings, output paths, the husk, usdrecord and ffmpeg commands, the clay session layer, the manifest. Its constants are the Render output spec as code. |
| `render_queue.bat` | Starts it in the workbench's environment. |
| `tests/run_tests.py` | The tests. |
