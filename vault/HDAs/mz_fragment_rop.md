---
type: hda
status: draft
hda: Havard::Lop/mz_fragment_rop::1.0
summary: The LOP that publishes one data file of a fragment, checked against the fragment type's rules.
---

# mz_fragment_rop

Writes its input stage as one data file of a fragment, after checking it against its type's rules in `fragment_types.json`. It exports what it is fed and never reshapes it: a file that doesn't fit is refused, with what to change in Message. The types are in [[Fragments]].

## Structure

```
input 1          the stage to publish

project_root     default $PROJECT
type             geo | binding | mtl | nodegraph | placement | scatter | lightrig | camera | render | edit
name             the fragment
variant_set      variant          geo, scatter, binding (lookVariant) and lightrig (lightVariant)
purpose          none | render | proxy                                       geo and scatter
base             the entity an edit is written against                       edit
trange           current | range (f: start, end) | stage (the input stage's start and end time codes)
artist           comment      status (placeholder | production_ready | locked)
Publish          Open Folder      message

output_path      <project_root>/_fragments/<type>/<name>/<file>, named as in Published USD filenames
customLayerData  fragment_type, fragment_arc, fragment_source, artist, comment, status, export_datetime_unix,
                 variant_set, variant, purpose (variant files), fragment_base (edit)

network          input → usd_rop write          writes <output>.publishing.<ext>, checked, then renamed
                 null not_published | sublayer published (the written file) → switch → output
```

## Notes

- One ROP writes one file. A geo variant, a purpose, a look or a rig alternative is its own ROP, fed only that data.
- Referenced types are authored under `/Root`. A placement, scatter, light rig or camera authored at its `/World` path is refused. A geo or scatter `/Root` must have no type.
- A new node takes the shape and colour of Houdini's USD ROP.
- An edit is checked against its base: every over must land on a prim the base has, and not inside an instance unless the edit sets `instanceable = false` on it. A def in an edit is refused.
- Variant files are put together by the fragment assembler in the [[Workbench]], not by the ROP.
- Publish stays disabled until the fields pass. A binding published without a variant once looks exist is refused, because it would overwrite the front door. The first look published next to a one-file binding is warned about, because assembling replaces that file.
- The ROP keeps what Houdini wrote in `customLayerData`, except `fragment_assembled`, which only the assembler writes.
- The output is not the input stage: it is the published file, loaded on its own. Before the first publish it is empty.
- Its checks are `fragment_publish.py`, shared with [[mz_fragment_export]] in Blender. The `.hdalc` is built from `houdini/src/mz_fragment_rop/` in the repository and rebuilt after the source changes.

## Open

- `migrate_to_fragment_rop.py` still converts old work files to the earlier model, with absolute light rigs, placements and cameras, and prunes.
