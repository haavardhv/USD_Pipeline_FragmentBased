# USD Pipeline, fragment based

Research for Myreze's Houdini Solaris USD pipeline: a data-oriented model where an entity (asset, set,
shot) is one file holding composition only, and all published data lives in typed fragments. It is
modelled on Netflix Animation Studios' ALab. Everything here is exploration until it is good enough to
become the pipeline.

This repository is the research's only source of truth. To work on it with Claude, start at `CLAUDE.md`.

The tools, their sources and the documentation live here. Test projects, such as Alhambra, stay local:
point the tools at a project tree (a folder with `fragment_types.json` at or above its content root).

| Folder | What it is |
|---|---|
| `fragment_types.json` | The fragment type registry: every type, how it enters a stage, where it lands and what its data files must look like. The ROP, the Blender exporter and the workbench read it from the project tree they work on, so a project tree holds a copy of this file. |
| `vault/` | The Obsidian vault: the source of truth for specs and decisions. Open the folder as a vault in Obsidian. Start at `Home.md`. |
| `houdini/` | HDAs: `mz_fragment_rop` (publishes one fragment data file and checks it against its type) and `mz_texture_rop` (1.0 and 2.0). Sources and build scripts in `houdini/src/`. |
| `blender/` | `mz_fragment_export`, the Blender 5.3 geo fragment exporter. `python blender/build_mz_fragment_export.py` (Python 3.11+) builds `blender/dist/mz_fragment_export-<version>.zip`. It shares `fragment_publish.py` with the fragment ROP. |
| `workbench/` | The workbench: compose entities, assemble fragment front doors, and inspect any USD file (project tree, dependency graph, scene graph, Storm viewport). `setup.bat` installs it and registers the right-click entries; `setup_viewport.bat` adds the viewport. See `workbench/README.md`. |
| `render/` | The render queue: renders shots on this machine into `$OUTPUT`, with Karma (husk) or a Storm greybox (usdrecord, JPEGs and an MP4), with a manifest beside the frames. Start it with `render_queue.bat`, after the workbench's `setup_viewport.bat`. See `render/README.md`. |
| `reference/ALab_structure/` | ALab with the heavy data stripped (22 MB): the folder structure and every small layer, for reading how ALab composes. See `ABOUT THIS COPY.md` and `OMITTED_FILES.txt`. ALab comes with its own licence: `LICENSE.md` there. |

## Houdini

Add `houdini/` to `HOUDINI_OTLSCAN_PATH`, for example in `houdini.env`:

```
HOUDINI_OTLSCAN_PATH = "V:/Projects_Havard/2026/USD_RND/USD_Pipeline_FragmentBased/houdini;&"
```

After changing a source, rebuild the HDA in hython (or Houdini's Python shell) with its build script,
for example `hython houdini/src/mz_fragment_rop/build_mz_fragment_rop.py`. The build scripts write
the `.hdalc` into `houdini/`.

## Blender

Build the zip as above, then drag it into Blender, or Edit > Preferences > Get Extensions > Install
from Disk.
