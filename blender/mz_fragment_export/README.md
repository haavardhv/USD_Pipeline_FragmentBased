# mz_fragment_export

A Blender 5.3 extension that publishes geo fragments: the same data files `mz_fragment_rop` writes in Houdini, checked by the same code (`fragment_publish.py`, shared with the ROP). The fragment assembler and the workbench can't tell which program wrote a file.

## Use

1. Make a collection named **Export**. Every collection directly inside it is one file.
2. Name each of those collections after the file it writes, in the filename grammar: `<fragment>[_<variant>][_<purpose>]`.

   | Collection | Writes |
   |---|---|
   | `env-urn` | `env-urn_geo_default.usdc` |
   | `env-urn_render` | `env-urn_geo_default_render.usdc` |
   | `env-urn_damaged_proxy` | `env-urn_geo_damaged_proxy.usdc` |

3. In the 3D view's sidebar (N), tab **Mz**, set Project Root (`$PROJECT` by default: the folder with `fragment_types.json` in it or above it), Variant Set if the collections name variants (like `damageVariant`), and Artist, Comment and Status.
4. **Check** lists what's wrong without writing anything. **Publish All** writes every collection that passes, and the button on a row writes only that one. A collection's own panel is in Properties > Collection.

Each publish writes into `<project root>/_fragments/geo/<fragment>/`. Then right-click that folder in Explorer, choose Assemble fragment, and the front door picks up the new files.

## What the file looks like

```
/Root                      untyped, carrying nothing
  /Body                    the collection's objects and meshes, as Blender names them
    /BodyMesh
      /Stone  /Moss        one GeomSubset per material slot, when a mesh uses more than one
```

The collection itself is no prim: its objects sit straight under `/Root`. Every variant and purpose of a fragment has the same prim paths as long as its objects have the same names, so one binding fragment fits them all. Modifiers are applied, a Subdivision Surface too, at its render levels. The files are Y-up and in metres, like everything in the pipeline.

## What the add-on changes, and why

Blender can't author this shape on its own, so the add-on rewrites Blender's export the same way every time, in `convert.py`:

- **`/Root`** loses its type and carries nothing. Blender's root prim is always an Xform, and a geo data file's root has no type: the front door types the prim it lands on.
- **The Z-up to Y-up rotation** Blender puts on `/Root` is multiplied into each object below it, so `/Root` carries nothing.
- **The colour space** Blender puts on `/Root`, `lin_rec709_scene`, is removed: it's USD's fallback, so nothing changes. Any other colour space moves onto each object below `/Root`.
- **Materials and bindings** are removed: materials are mtl fragments and the assignments are a binding fragment. Blender writes them only so it writes the per-face subsets of the material slots, which stay. A slot's subset is named after its material, which is a name and nothing more here: give each slot a material with the name you want to bind to.
- **`Body.001` becomes `Body`.** Blender keeps object and mesh names unique in the whole .blend, so the second variant's `Body` is `Body.001`. The suffix goes, so every variant has the same prim paths, unless a sibling already has that name.

Nothing the artist chose changes: names, hierarchy and geometry stay as Blender wrote them.

## Checks

Before Blender writes anything: the collection name, Variant Set when there's a variant, the fields `mz_fragment_rop` checks (a locked file, a missing `fragment_types.json`), a collection without a mesh that renders, a used material slot without a material, two collections writing the same file, and a scene Unit Scale other than 1. Lights, cameras and curves in a collection are left out, with a warning. Objects hidden for render are left out.

After: `check_file()` from `fragment_publish.py`, exactly as in the ROP, and a warning for prim names that aren't PascalCase, the vault's Prim names rule.

## Files

| File | What it is |
|---|---|
| `__init__.py` | Registers the add-on; makes Blender's own `pxr` importable. |
| `naming.py` | Collection name to fragment, variant and purpose; the prim name. No Blender. |
| `convert.py` | Blender's export to the fragment's shape. Only `pxr`, no Blender. |
| `publish.py` | Which collections publish, the Blender checks, the exporter's settings, and the publish. |
| `ui.py` | The Mz sidebar panel, the Collection panel and their operators. |
| `shared/` | Loads `fragment_publish.py`: from the zip, or from `houdini/src/mz_fragment_rop/` when run from the source tree. |

## Build

```
python V:/Projects_Havard/2026/USD_RND/USD_Pipeline_FragmentBased/blender/build_mz_fragment_export.py
```

It writes `blender/dist/mz_fragment_export-<version>.zip` with `fragment_publish.py` inside. Install it by dragging it into Blender, or Edit > Preferences > Get Extensions > Install from Disk. Rebuild after changing the add-on or `fragment_publish.py`.

## Tested

Headless with Blender 5.3.1 (the `bpy` package), publishing into a copy of the demo project: four collections (`env-urn`, two variants by render and proxy) with a two-slot mesh, a parented object, a nested collection and a light. All four files passed `check_file()` and had the same prim paths. The fragment assembler made a front door from them with every check passing, and they open in the workbench. A collection with a bad name, one with an empty slot, and republishing after a change were also tested. The zip installs as an extension. The panels haven't been seen in Blender's interface yet: headless Blender doesn't draw them.
