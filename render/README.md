# Render queue

Renders fragment-pipeline shots on this machine, one after another, into the output tree: with Karma
through husk, or as a fast Storm greybox through usdrecord, with an MP4 at the end if you like. What
goes where under `$OUTPUT` is the vault's `Rendering/Render output.md`; what the tool does is
`Rendering/Render queue.md`. This page is how to use it.

## Start it

Run `workbench\setup_viewport.bat` once: the render queue uses the workbench's Python environment, and
the viewport one brings usdrecord and ffmpeg for the greybox. (`setup.bat` is enough for Karma alone.)
Then double-click `render_queue.bat`, or drop a shot file or the project folder on it.

On first start, check the fields at the top left. They are remembered.

- **Project**: the project root, the folder with `fragment_types.json` (`S:\2026\Alhambra`). Any folder or
  file inside it works too.
- **Output root**: `$OUTPUT`, where frames go. Taken from the `OUTPUT` environment variable if it's set.
- **Tools**: each found for you, or browse to it.
  - **husk** comes from `$HFS`, your Steam libraries (`steamapps\common\Houdini Indie\bin\husk.exe`) or
    SideFX installs, newest first.
  - **usdrecord** and **ffmpeg** come from the viewport environment (`%LOCALAPPDATA%\EntityComposer\viewenv`)
    or PATH.

## Render

1. Pick one or more shots on the left. The right side shows the first one: its file, frame range, whether
   its camera is at `/World/Cameras/Main`, and anything that stops it rendering.
2. Pick the **Renderer**: Karma, Storm greybox or Embree greybox (below).
3. For Karma, pick the **Settings**: the render settings prims the shot sublayers (`/Render/Final`,
   `/Render/Animatic`). Their resolution, camera, products and vars are shown below. **Engine** overrides
   the settings' engine. **Skip frames already on disk** resumes a version: untick Next free, pick the
   version, tick this.
4. Frames follow the shot's range unless you untick it. **Version** is the next free one unless you untick
   it (one shot at a time).
5. **Output and command** shows the folder, each file name and the exact command.
6. **Render** queues the selected shots and starts. **Add to queue** queues them without starting.
   Each selected shot gets its own range and version.

The queue runs one job at a time. **Stop** kills the renderer (or ffmpeg) and pauses the queue, and the
job is marked stopped in its manifest. Double-click a job (or **Open folder**) to open its version folder.
The renderer's output shows in the log while it runs and is kept as `husk.log` or `usdrecord.log` beside
the frames.

## Greybox

The Storm greybox draws the shot the way the workbench viewport does, through the shot's camera, with
every surface the same grey: seconds per frame instead of minutes. It needs no render settings.

The Embree greybox runs the same usdrecord with `--renderer Embree`, OpenUSD's small CPU ray tracer:
smooth edges and ambient occlusion, slower than Storm. Embree ignores materials, so the clay doesn't apply
and surfaces take their display colour. The queue asks usdrecord which renderers it has and greys Embree
out when the viewport environment's OpenUSD was built without it, as the conda-forge build is.

- **Geometry**: proxies (fast; an asset without a proxy shows its default geometry only) or render geometry.
- **Light**: a **dome work light** (the default, like Houdini's Dome Light work light: a soft sky with one
  bright patch, so surfaces shade by the way they face, with the shot's lights off), the shot's own lights, a camera light only (the session layer switches
  `/World/Lighting` off, dome light included), or both.
- **Size** is the width; the height follows the camera. **Complexity** is subdivision, as in usdview.
- **Make an MP4** runs ffmpeg once the frames are done: H.264 at the shot's frame rate, beside the frames.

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
| `render_queue.py` | The window and the job runner (one `QProcess` per job). |
| `husk_job.py` | Everything else, without Qt: shots, render settings, output paths, the husk, usdrecord and ffmpeg commands, the clay session layer, the manifest. Its constants are the Render output spec as code. |
| `render_queue.bat` | Starts it in the workbench's environment. |
| `tests/run_tests.py` | The tests. |
