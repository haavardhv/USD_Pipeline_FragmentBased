# Render queue

Renders fragment-pipeline shots with husk on this machine, one after another, into the output tree. What
goes where under `$OUTPUT` is the vault's `Rendering/Render output.md`; what the tool does is
`Rendering/Render queue.md`. This page is how to use it.

## Start it

Run `workbench\setup.bat` (or `setup_viewport.bat`) once: the render queue uses the workbench's Python
environment. Then double-click `render_queue.bat`, or drop a shot file or the project folder on it.

On first start, fill in the three fields at the top left. They are remembered.

- **Project**: the project root, the folder with `fragment_types.json` (`S:\2026\Alhambra`). Any folder or
  file inside it works too.
- **Output root**: `$OUTPUT`, where frames go. Taken from the `OUTPUT` environment variable if it's set.
- **husk**: found for you in `$HFS`, your Steam libraries (`steamapps\common\Houdini Indie\bin\husk.exe`)
  and SideFX installs, newest first. Browse to another one if needed.

## Render

1. Pick one or more shots on the left. The right side shows the first one: its file, frame range, whether
   its camera is at `/World/Cameras/Main`, and anything that stops it rendering.
2. Pick the **Settings**: the render settings prims the shot sublayers (`/Render/Final`, `/Render/Animatic`).
   Their resolution, camera, products and vars are shown below.
3. Frames follow the shot's range unless you untick it. **Version** is the next free one unless you untick
   it (one shot at a time). **Engine** overrides the settings' engine. **Skip frames already on disk**
   resumes a version: untick Next free, pick the version, tick this.
4. **Output and command** shows the folder, each file name and the exact husk command.
5. **Render** queues the selected shots and starts. **Add to queue** queues them without starting.
   Each selected shot gets its own range and version.

The queue runs one job at a time. **Stop** kills husk and pauses the queue, and the job is marked
stopped in its manifest. Double-click a job (or **Open folder**) to open its version folder. husk's output
shows on the right while it runs and is kept as `husk.log` beside the frames.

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

The tests build a small project in a temp folder and render it with a fake husk, offscreen, in a few
seconds. Given a project root, they also list that project's shots and what each renders with, read-only.

## Files

| File | What it is |
|---|---|
| `render_queue.py` | The window and the job runner (one `QProcess` per job). |
| `husk_job.py` | Everything else, without Qt: shots, render settings, output paths, the husk command, the manifest. Its constants are the Render output spec as code. |
| `render_queue.bat` | Starts it in the workbench's environment. |
| `tests/run_tests.py` | The tests. |
