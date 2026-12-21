---
type: spec
status: draft
summary: Where rendered frames go under $OUTPUT, what they are called, and what is written beside them.
---

# Render output

The output tree, on the NAS that `$OUTPUT` points at (see [[Environment variables]]). The colour space of a Karma render is in [[Colour configuration]]. The render settings a frame is made with are in [[Render settings]].

## Structure

```
$OUTPUT/
└── <sequence>/                                      kilo/
    └── <shot>/                                      kilo-0010/
        ├── 3d/
        │   └── v###/                                own counter
        │       ├── <shot>_3d[_<product>]_v###.####.exr               a Karma render
        │       ├── <shot>_3d_v###.####.png                           or a greybox
        │       ├── <shot>_3d_v###.mp4                                its movie, if made
        │       ├── session.usda                                      the greybox's clay
        │       ├── worklight.hdr                                     its dome work light, if used
        │       ├── manifest.json
        │       └── husk.log | usdrecord.log
        ├── comp/
        │   └── v###/                                own counter
        │       ├── <shot>_comp[_<descriptor>]_v###.####.exr
        │       └── manifest.json
        └── encode/
            └── v###/                                the comp version it was made from
                ├── <project>_<shot>_encode[_<descriptor>]_v###.<ext>
                └── manifest.json

<shot>       the shot's entity name, from Entity names                kilo-0010
<product>    the render product's name, as a token, only when the settings have more than one
             Beauty → beauty, DeepShadow → deep-shadow
####         the frame, four digits
```

## Notes

- `$OUTPUT` is the project's own folder on the NAS, so no path below it names the project.
- The output path is built by whatever starts husk, never stored in USD. A render fragment serves every shot, so it can't name one, and USD doesn't expand variables (see [[File paths]]). husk gets the path with `-o`, one per product, and expands `$F4` itself.
- The render settings stay out of the filenames. Which settings made a version, and whether it is a Karma render or a greybox, is in its manifest; the extension tells the two apart at a glance.
- One render is one version folder. A new render takes the next free version; resuming one renders into the same folder and skips the frames already there.
- `manifest.json` says what made the frames: the shot file relative to `$PROJECT`, the SVN revision of the checkout, the render settings prim, the camera, resolution, products and their vars, the frame range, the husk command, the OCIO config, user, machine, start and end times, exit code, frames written, the timing (the first frame with the scene's loading, seconds per frame after it, the whole render), the movie and the view it was made through, and a status (`running`, `done`, `failed`, `stopped`).
- `husk.log` or `usdrecord.log` is the renderer's own output for that render, and the movie maker's when it made a movie.
- A Karma render is scene-linear ACEScg EXR. A greybox is a viewport capture: 8-bit sRGB PNG, lossless and never graded, and its movie is H.264 at the shot's frame rate, each frame held for the render's step. A Karma render's movie is its first product, through OCIO to the sRGB display with the ACES SDR view, also H.264 at the shot's frame rate: a preview to watch, not a deliverable.
- A greybox draws every surface in one grey through `session.usda`, a session layer that binds a clay material on `/World`, stronger than every binding below it. Lit by the dome work light, the same layer deactivates `/World/Lighting`; the dome work light is a DomeLight in that layer, its sky `worklight.hdr`. It is part of that render only: no published file changes.
- Comp and encode come from the earlier research and have no tool yet. Only `3d/` is written today, by the [[Render queue]]. A movie stays beside its frames: it is a preview of a 3d version, not an encode of a comp.

## Open

- Is the shot folder `kilo-0010` (the entity name, as in [[Work tree]]) or `0010`? `kilo-0010` is used until this is settled.
- One multipart EXR per product, or one file per AOV? Which compression?
- The manifest records the SVN revision, but a single-machine render reads the working copy as it is. Pinning a farm render to a revision needs a checkout at that revision.
- Does `$WORK/proxy/` mirror this tree below `$OUTPUT`, as in the earlier research?
- A project folder migrated into `content/` keeps its own names. Can its shots clash with ours under `$OUTPUT`?
