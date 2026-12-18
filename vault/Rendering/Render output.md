---
type: spec
status: draft
summary: Where rendered frames go under $OUTPUT, what they are called, and what is written beside them.
---

# Render output

The output tree, on the NAS that `$OUTPUT` points at (see [[Environment variables]]). The image format and colour space are in [[Colour configuration]]. The render settings a frame is made with are in [[Render settings]].

## Structure

```
$OUTPUT/
└── <sequence>/                                      kilo/
    └── <shot>/                                      kilo-0010/
        ├── 3d/
        │   └── v###/                                own counter
        │       ├── <shot>_3d_<settings>[_<product>]_v###.####.exr
        │       ├── manifest.json
        │       └── husk.log
        ├── comp/
        │   └── v###/                                own counter
        │       ├── <shot>_comp[_<descriptor>]_v###.####.exr
        │       └── manifest.json
        └── encode/
            └── v###/                                the comp version it was made from
                ├── <project>_<shot>_encode[_<descriptor>]_v###.<ext>
                └── manifest.json

<shot>       the shot's entity name, from Entity names                kilo-0010
<settings>   the render settings prim's name, as a token              Final → final, AnimaticLow → animatic-low
<product>    the render product's name, as a token, only when the settings have more than one
####         the frame, four digits
```

## Notes

- `$OUTPUT` is the project's own folder on the NAS, so no path below it names the project.
- The output path is built by whatever starts husk, never stored in USD. A render fragment serves every shot, so it can't name one, and USD doesn't expand variables (see [[File paths]]). husk gets the path with `-o`, one per product, and expands `$F4` itself.
- One render is one version folder. A new render takes the next free version; resuming one renders into the same folder and skips the frames already there.
- `manifest.json` says what made the frames: the shot file relative to `$PROJECT`, the SVN revision of the checkout, the render settings prim, the camera, resolution, products and their vars, the frame range, the husk command, the OCIO config, user, machine, start and end times, exit code, frames written and a status (`running`, `done`, `failed`, `stopped`).
- `husk.log` is husk's own output for that render.
- Comp and encode come from the earlier research and have no tool yet. Only `3d/` is written today, by the [[Render queue]].

## Open

- Is the shot folder `kilo-0010` (the entity name, as in [[Work tree]]) or `0010`? `kilo-0010` is used until this is settled.
- [[Filename grammar]] bans the word `final`, but `render-final` is the example render fragment, so its frames are called `..._3d_final_...`. Rename the fragment, or allow the word in a settings token?
- One multipart EXR per product, or one file per AOV? Which compression?
- The manifest records the SVN revision, but a single-machine render reads the working copy as it is. Pinning a farm render to a revision needs a checkout at that revision.
- Does `$WORK/proxy/` mirror this tree below `$OUTPUT`, as in the earlier research?
- A project folder migrated into `content/` keeps its own names. Can its shots clash with ours under `$OUTPUT`?
