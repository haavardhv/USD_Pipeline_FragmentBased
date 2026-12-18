# mz_fragment_rop

`Havard::mz_fragment_rop::1.0` is a LOP that publishes its input stage as the data files of one fragment. It writes into `_fragments/<type>/<name>/` under the project root. The folder's name comes from `fragments_folder` in `fragment_types.json`. It sits beside `mz_usd_rop`, which is unchanged.

It never writes entity files or front doors. Those are composition, and they come from the right-click tools in `tools/entity-composer/` of the fragments project tree: Compose entity and Assemble fragment.

## Files

| File | What it is |
|---|---|
| `fragment_publish.py` | The checks: fields, and the file against its type's rules. Uses pxr only, so it runs and is tested outside Houdini. |
| `fragment_rop_module.py` | The buttons: Publish, Open Folder and the message box. Houdini only. |
| `build_mz_fragment_rop.py` | Builds `lop_Havard--mz_fragment_rop-1.0.hdalc`. It joins the two files above into the asset's PythonModule, so the asset needs nothing outside itself. |
| `migrate_to_fragment_rop.py` | Swaps `mz_usd_rop` for this ROP in a copied work file. |

## Build

```
hython V:/Projects_Havard/2026/USD_RND/USD_Pipeline_FragmentBased/houdini/src/mz_fragment_rop/build_mz_fragment_rop.py
```

Or, in Houdini's Python Shell:

```
exec(open(r"V:/Projects_Havard/2026/USD_RND/USD_Pipeline_FragmentBased/houdini/src/mz_fragment_rop/build_mz_fragment_rop.py").read())
```

Running it again updates the asset in place.

## What it writes

**The ROP exports what it is fed, and checks it.** It doesn't cut, rename, re-root or add anything to the data. Artists author the data the way the fragment type says, and the ROP refuses anything else, saying in Message what to change. One ROP writes exactly one file.

1. Inside the asset, a USD ROP writes the input to `<final name>.publishing.<ext>` in the fragment's own folder. Anonymous layers are flattened into it, and layers loaded from disk stay as arcs. Because it is the same folder, relative paths are already right.
2. `check_file()` checks it against its type's rules, `types.<type>.file` in `fragment_types.json`.
3. If it fits, the provenance tags go into the layer metadata, and the default prim is set when there's exactly one root prim. The file is then written under its final name. If it doesn't fit, the temporary file is deleted and the published file is left as it was.

| Type | File | Must look like |
|---|---|---|
| geo | `<name>_geo_<variant or default>[_render/_proxy].usdc` | one root prim, `/Root`, with no type and carrying nothing, with the meshes below. Houdini can't take a type away once a node has written one, so author `/Root` untyped from the start |
| binding | `<name>_binding.usda`, or `<name>_binding_<look>.usda` per look | the asset's look: `/Root` (def or over, untyped), `material:binding` relationships to slots `/Root/Mtl/<Slot>`, each slot filled by a reference to an mtl fragment (the only composition allowed). Every bound slot is filled and every filled slot is bound. Geometry goes above the Layer Break; material references and assignments go below it |
| mtl | `<name>_mtl.usda` | `/Root`, a Material |
| nodegraph | `<name>_nodegraph.usda` | one NodeGraph, any name |
| placement | `<name>_placement.usda` | `/Root`, untyped and carrying nothing, with the placed entities below; every prim it places sets its full transform, ops and `xformOpOrder`. Referenced onto `/World/Environment/<Name>` (set) or `/World/Props/<Name>` (shot) |
| scatter | `<name>_scatter_<variant or default>[_render/_proxy].usdc` | like geo: `/Root`, untyped and carrying nothing, with one PointInstancer below it whose prototypes reference entities. Assemble fragment writes the front door, which payloads the file onto `/Root` itself, or the render and proxy files onto `/Root/Render` and `/Root/Proxy` (Scopes of kind group), with extentsHint. The instancer then sits right under the prim it lands on. Lands like placement |
| lightrig | `<name>_lightrig.usda`, or `<name>_lightrig_<variant>.usda` per alternative | `/Root`, untyped and carrying nothing, with the rig's lights below. Referenced onto `/World/Lighting/<Name>`. Alternatives (day, night) use Variant Set `lightVariant`, one ROP each, and assemble like looks |
| camera | `<name>_camera.usdc` | `/Root`, the Camera. Referenced onto `/World/Cameras/Main` in a shot, its one camera |
| edit | `<name>_edit.usdc` | sublayered: absolute paths, overs only (never defs), written against Base. Every over lands on a prim Base has, and not inside an instance unless the edit sets `instanceable = false` on it. A prune is an edit that only deactivates or hides |

**Referenced types** (placement, scatter, light rig, camera) are authored under `/Root`, like an asset's geo. A root that only holds other prims (geo, scatter, placement, light rig, binding) has no type: the entity or the front door types the prim it lands on. A camera's root is the Camera itself, so it keeps its type. The entity composer references each onto its own landing prim, `/World/<Area>/<Name>`, and writes `kind = "group"` on it, so several layout or lighting layers live side by side, each one its own file and its own row in the entity. In the work file, reference the `/Root` branch onto where it lands to work in context. Lights can't link to geometry outside their rig, since a reference can't reach outside the prim it lands on.

**Edits** are the one sublayered type. They sit above the set in a shot (or above the referenced fragments in a set), so their overs win, and they replace the old prune type.

**Every file:** no sublayers of its own (use a Layer Break). Files with a `/Root` also have no variant sets or kind on it.

**Geo fields:** Variant Set, Variant and Purpose say which file a geo ROP writes. They go into the file name and the metadata, and they never change the data. The names `Geo`, `Render` and `Proxy` appear in only one place, the front door that Assemble fragment writes. It payloads each file's `/Root` onto `/Root/Geo/Render`, `/Root/Geo/Proxy` or `/Root/Geo`, from the file's metadata.

**Looks:** a binding can have several looks, like a clean and a mossy column. Each look is one complete binding file, published by its own ROP with Variant Set `lookVariant` and Variant set to the look's name: `env-column_binding_mossy.usda`. Assemble fragment then writes `env-column_binding.usda` as the front door, with a `lookVariant` whose variants each reference one look onto `/Root` (a reference, not a payload, so the look is there when the geometry is unloaded). The entity doesn't change. Which types can have variant files, and how the front door brings them in, is `variants` per type in `fragment_types.json`.

A binding with one look stays one file, `<name>_binding.usda`. When you publish the first look of an asset that already has a one-file look, the ROP warns: assembling turns `<name>_binding.usda` into the front door and replaces what's in it, so publish that look as a variant too. Publishing without a variant once looks exist is refused, because it would write over the front door.

**What the ROP adds:** `fragment_type`, `fragment_arc`, `fragment_source` (the hip file and the ROP path), artist, comment, status, the export time and, for geo, `variant_set`, `variant` and `purpose`, all in `customLayerData`. An edit also gets `fragment_base`, and a look gets `variant_set` and `variant`. Whatever Houdini wrote there stays, except `fragment_assembled`, which only the assembler writes: Houdini copies it from the input's front door.

**Publish stays greyed out** until the fields are valid: a type, a name in the grammar, a valid Variant/Variant Set/Purpose, an edit's Base, the output not `locked`, and no other fragment ROP in the scene writing the same file. The input's shape is checked when you press Publish, and Message lists what doesn't fit.

**Output.** The ROP's output is the file it published, loaded on its own (a sublayer), so you can see what was exported. Before the first publish the output is an empty stage.

## Tested

Tested outside Houdini:
- **The checker** accepts all 29 data files in `PROJECT_TREE_FRAGMENTS` and refuses Alhambra's original component outputs, each with its reason. For example, the column model has a variant set and an Xform root, the tree model has kind and a transform on its root, the layout's five placed prims lack `xformOpOrder`, and the lookdevs reference their material.
- **A full publish** (temporary file, check, final file) leaves the data unchanged.
- **A refused publish** leaves the previously published file alone.

Not tested yet: the HDA itself and the migration inside Houdini, since there is no Houdini where these were written.

## Migration

```
hython V:/Projects_Havard/2026/USD_RND/USD_Pipeline_FragmentBased/houdini/src/mz_fragment_rop/migrate_to_fragment_rop.py <work file> <fragments project tree> [--dry-run]
```

Add `--rename env-stone=env-pebbles` for names changed in the fragments tree since. Run `--dry-run` first: it writes `<work file>_migration_plan.txt` and saves nothing. It refuses any work file that isn't under a `*_FRAGMENTS` folder. The script only swaps and names the ROPs. Networks that author a whole component, or a lookdev with materials in it, have to be re-authored before their ROPs will publish. Each ROP says why in Message. In the 22 ROPs of `workfile_havard_v003`:

- **14 become fragment ROPs, and the 5 geo ones split into one ROP per file:**
  - geo: Column (6: three variants by two purposes), Pebbles (10, as `env-pebbles`), Fence, Floor and Tree (1 each). The extra ROPs sit in a row beside the first, on the same input, named `<old name>_<variant>_<purpose>`. Nodes that were downstream of the old geo ROP are connected to its input, since one file can't stand in for the whole asset
  - binding: Column, Fence, Pebbles (`env-pebbles`)
  - mtl: mtl-stone
  - nodegraph: mtlf-flakes
  - placement: set-alhambra
  - lightrig: set-alhambra-natural
  - camera: test-0010-cam-a
  - prune: test-0010, with base `sets/set-alhambra.usda`
- **8 become nulls:** the five asset assemblies, the set assembly, the shot assembly and the shot layout. They keep their names and connections and carry a comment, because entity files are composed, not published.
- **An extra mtl ROP** is added beside a lookdev ROP when that network defines a material itself rather than referencing one. That is the case for Pebbles: its material becomes `mtl/mtl-pebbles`. An asset's own material is named `mtl-` plus the asset name without its prefix.
- **`$PROJECT`** is set to the fragments tree.
- **Loader file paths** are moved where the data has one new home, for example `assets/architecture/env-column/env-column.usda` becomes `assets/architecture/env-column.usda`. The set's old `_layout` and `_lighting` files have no single new home, so loaders that read them are listed under CHECK and left for you to decide.
