---
type: tool
status: draft
summary: The desktop tool that renders shots on one machine, with Karma or as a Storm greybox, into the output tree.
---

# Render queue

Renders shots on the machine it runs on, one job after another, into [[Render output]]: with Karma through husk, or as a fast greybox through usdrecord, OpenUSD's command-line render with Storm, the GL viewport. It reads the project tree and writes only under `$OUTPUT`. Its source and manual are `render/` in the repository.

## Structure

```
reads        content/*/shots/<sequence>/<shot>.usda      the shots, their frame range and fps
             /Render/<Name>                              the render settings each shot sublayers (Karma)
             /World/Cameras/Main                         that the shot has its camera
writes       $OUTPUT/<sequence>/<shot>/3d/v###/          frames, manifest.json, the renderer's log, the MP4 if
                                                         ticked; for a greybox also session.usda
runs         Karma     husk --settings <Name> -f -n -i -o <one path per product> --make-output-path -V 2a <shot>
             greybox   usdrecord --camera /World/Cameras/Main --frames <start>:<end>[x<step>] --purposes proxy|render
                         --complexity low --imageWidth --colorCorrectionMode sRGB --sessionLayer session.usda
                         --disableCameraLight <shot> <frames>.####.png
             preview   the same, one frame, 640 px, into a temporary folder
             movie     greybox: ffmpeg, H.264, after the frames are done
                       Karma: exr_movie.py, the first product's EXRs through OCIO (sRGB display, ACES SDR
                         view) piped into ffmpeg, H.264 tagged BT.709
job          Karma     shot, settings, frames, version, engine, skip existing, movie, extra arguments
             greybox   shot, frames, version, light (the dome work light or the shot's), size, proxies,
                         movie, extra arguments
opens from   render_queue.bat, or a shot file or the project folder dropped on it
```

## Notes

- It composes only `/Render` and `/World/Cameras`, with payloads unloaded, so listing a heavy shot is quick. Even so, the shot's sublayers have to be opened, which can take a second, so shots are read on a thread of their own: the picked shot first, then the rest ahead of time. Until a shot is read, its Settings menu shows a spinner and Render waits.
- A Karma movie converts with `$OCIO` when the project sets one, else OCIO's built-in ACES studio config, from the colour space the EXR names, or ACEScg when it names none (see [[Colour configuration]]). The view is ACES 2.0 SDR where the config has it, ACES 1.0 SDR Video otherwise. It needs the `opencolorio` and `OpenEXR` Python packages, which `setup_viewport.bat` installs.
- A job's speed comes from its frames' file times, the same for husk and usdrecord: the first frame from the job's start, which includes loading the scene, then the average between frames, and the time left at that pace. The queue, the log and the manifest show it.
- The log has one section per job; the System panel beside it reads CPU and RAM itself, and NVIDIA GPUs through `nvidia-smi`.
- A version is claimed when its job starts: the manifest is written before husk runs, so two jobs on one shot never share a folder.
- Test frame renders the shot's first frame into a temporary folder, to check husk starts and is licensed before anything goes into `$OUTPUT`.
- For a husk under a Steam library it sets `SteamAppId` to Houdini Indie's, as Steam does for programs it starts, so the Steam licence applies. Steam has to be running.
- It sets `PROJECT`, `OUTPUT` and, when the project keeps one in `houdini/ocio/`, `OCIO` for husk.
- usdrecord's camera light is always off. usdrecord can't turn the scene's lights off, so a greybox lit by the dome work light deactivates `/World/Lighting` in its session layer. Lights outside `/World/Lighting` stay on.
- The dome work light, the default, stands in for Houdini's Dome Light work light, added by the session layer. Storm casts no shadows from a dome, and a uniform white dome lights every surface alike, so the image goes flat. The work light's sky is brighter above, dark below and has one soft bright patch, so surfaces shade by the way they face. Its values are constants in `husk_job.py`.
- The greybox preview renders one frame through the same usdrecord path as the real render, 640 px wide, into a temporary folder, again whenever the light, proxies, shot or frame change. A change while one renders waits for it, and only the newest is rendered.
- Storm's anti-aliasing is fixed at 4× MSAA, and the viewport environment's conda-forge OpenUSD has no Embree, so a greybox has Storm's edges.
- A greybox ignores render settings, so it works on any shot with a camera. Its sizes are offered as resolutions from the camera's aspect. Complexity is fixed at low.
- It runs in the [[Workbench]]'s Python environment and takes its look. Where Qt there can't read SVG images, it draws the look's ticks and arrows as PNGs, or checkboxes show no tick and menus no arrow. The greybox and the movies need the viewport environment (`setup_viewport.bat`), which brings usdrecord, ffmpeg, OpenColorIO and OpenEXR.

## Open

- Does a Steam husk licence this way while Houdini itself is open? Steam allows one Houdini session at a time.
- Should it render comp and encode too, or hand off to the farm once there is one?
- Does Storm honour the clay over bindings inside native instances? UsdShade resolves it that way; Storm is untested.
