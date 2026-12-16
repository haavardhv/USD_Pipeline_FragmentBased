---
type: hda
status: draft
hda: Havard::Lop/mz_fragment_rop::1.0
summary: The LOP that publishes one data file of a fragment, checked against the fragment type's rules.
---

# mz_fragment_rop

Writes its input stage as one data file of a fragment, after checking it against its type's rules in `fragment_types.json`. It exports what it is fed and never reshapes it: a file that doesn't fit is refused, with what to change in Message.

## Structure

```
input 1          the stage to publish

project_root     default $PROJECT
type             geo | binding | mtl | nodegraph | placement | lightrig | camera | prune     (from fragment_types.json)
name             the fragment
variant_set      variant          geo and binding only
purpose          none | render | proxy                                                   geo only
base             the entity a prune is written against                                   prune only
trange, f        artist       comment       status (placeholder | production_ready | locked)
Publish          Open Folder      message

output_path      <project_root>/_fragments/<type>/<name>/
                   geo                  <name>_geo_<variant | default>[_<purpose>].usdc
                   binding, one look    <name>_binding.usda
                   binding, looks       <name>_binding_<look>.usda       variant_set lookVariant, variant <look>
                   camera, prune        <name>_<type>.usdc
                   every other type     <name>_<type>.usda
customLayerData  fragment_type, fragment_arc, fragment_source, artist, comment, status, export_datetime_unix,
                 variant_set, variant (geo, looks), purpose (geo), fragment_base (prune)

network          input → usd_rop write          writes <output>.publishing.<ext>, checked, then renamed
                 null not_published | sublayer published (the written file) → switch → output
```

## Notes

- One ROP writes one file. A geo variant, a purpose or a look is its own ROP, fed only that data.
- Variant files are put together by the fragment assembler, not the ROP. It writes the front door `<name>_<type>.usda`, with the variant set and an arc to each file: payloads for geo, references onto `/Root` for looks. Which types do this is `variants` per type in `fragment_types.json`.
- A look is a complete binding: bindings to slots under `/Root/Mtl`, each slot filled by a reference to an mtl fragment. Its variant set is always `lookVariant` ([[VariantSet names]]).
- Publish stays disabled until the fields pass. A binding published without a variant once looks exist is refused, because it would overwrite the front door. The first look published next to a one-file binding is warned about, because assembling replaces that file.
- The ROP keeps what Houdini wrote in `customLayerData`, except `fragment_assembled`, which only the assembler writes.
- The output is not the input stage: it is the published file, loaded on its own. Before the first publish it is empty.

## Open

- The fragment model isn't a spec in this vault yet. Its type rules live in `fragment_types.json`, marked proposed.
- The `.hdalc` is built from `src/mz_fragment_rop/` in the HDA repository, and must be rebuilt after the source changes.
- It writes into `_fragments/` at the project root, which [[Project tree]] doesn't have.
