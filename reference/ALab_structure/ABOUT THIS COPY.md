# ALab, structure only

A 31 MB copy of Netflix Animation Studios' ALab (structure v2.3.0 plus the v2.2.0 packages) for reference. It keeps every layer and every composition arc, and none of the heavy data. The full 100 GB project is next to it in `../ALab`.

## What was kept and what was dropped

| Files | In this copy |
|---|---|
| `.usda` (2,578) | Copied unchanged |
| `.usd` (1,759) | Rewritten as **text** under the same name. Every prim, type, kind, variant, arc, property and metadata is kept. Arrays longer than 16 elements are emptied, and time samples are cut to the first and last. |
| `.usdc` (214) | Stripped the same way, but still crate (binary), because the extension requires it. Read them with `usdcat`. |
| Textures, splats, `.ply` and other files (9,718) | Left out. Each one is listed in `OMITTED_FILES.txt` with its size, so texture names and folders can still be looked up. |

Short arrays survive, so extents, `extentsHint`, constant display colours and `xformOpOrder` still hold real values. The meshes are empty: they have no points, face counts or UVs.

## Checked

`ALab/entry.usda` composes in this copy to the same stage as the full project:

- 48,593 prims, counting instance proxies
- 29 cameras
- frames 1004–1057
- 387 prototypes

Every prim has the same path, type, kind, variant selection and instancing. Missing textures only show up as unresolved asset paths.

## Also here

- `ALab vs USD Pipeline.md`: ALab compared with our pipeline.
- `ALab fragments explained.md`: the entity, domain layer and fragment system, step by step.
- `README.md`, `LICENSE.md`, `docs/src/pages/*.md` and `docs/public/*.svg`: ALab's own docs and diagrams.

## How it was made

The script `alab_skeleton.py`, saved next to this file, built this copy. Rebuild with `python -I alab_skeleton.py <Netflix_Demo_Project> <empty dest>`. It opens each source layer as an anonymous layer, strips it and exports it, so the source files are never saved. It took 51 seconds.
