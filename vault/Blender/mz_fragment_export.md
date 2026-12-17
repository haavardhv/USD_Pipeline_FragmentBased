---
type: tool
status: draft
summary: The Blender add-on that publishes geo fragment data files, checked by the same code as mz_fragment_rop.
---

# mz_fragment_export

Publishes every collection inside a collection named `Export` as one geo data file. The files are the same as [[mz_fragment_rop]] writes, and checked by the same code, so the fragment assembler and the [[Workbench]] can't tell which program wrote them.

## Structure

```
Export/                          the collection the add-on reads
  <fragment>[_<variant>][_<purpose>]       one collection, one file      env-urn_damaged_proxy

panel            3D view sidebar (N), tab Mz: project root, variant set, artist, comment, status
                 Check | Publish All | publish one row

writes           <project root>/_fragments/geo/<fragment>/<fragment>_geo_<variant | default>[_<purpose>].usdc

file             /Root                    untyped, carrying nothing
                   /<Object>/<Mesh>       the collection's objects, as Blender names them
                     /<Slot>              a GeomSubset per material slot, named after its material
```

## Notes

- Blender can't author the fragment shape itself, so the add-on reshapes its export the same way every time. It removes `/Root`'s type and Blender's colour space on it (USD's fallback), pushes the Z-up to Y-up rotation down into the objects, removes materials and bindings but keeps the slot subsets, and drops Blender's `.001` name suffixes.
- Nothing the artist chose changes: names, hierarchy and geometry stay as Blender wrote them.
- A slot's material is only a name here: give each slot a material named after the slot to bind to. Materials are mtl fragments and the assignment is a binding, both made in Houdini.
- The collection is no prim: its objects sit straight under `/Root`. A fragment's variants and purposes share prim paths as long as their objects share names, so one binding fits them all.
- Modifiers are applied, a Subdivision Surface too, at its render levels.
- After publishing, assemble the fragment in the Workbench to update its front door.

## Open

- The panels haven't been seen in Blender's interface yet. They were tested headless only.
- Geo only. Should it publish scatter fragments too?
