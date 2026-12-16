---
type: tool
status: draft
summary: The desktop tool that writes entity files and fragment front doors, and inspects any USD file.
---

# Workbench

One window for composing entities, assembling fragment front doors and looking at any USD file. It writes composition only: data comes from Houdini and Blender. Its source and its full manual are `workbench/` in the repository.

## Structure

```
writes       entity files                the entity composer: fragments, their order, landing prims,
                                         a shot's set and frame range, variant selections
             front doors                 the fragment assembler: variant sets, arcs, purposes, extentsHint
             renames                     a fragment or entity renamed, every path to it re-pointed

views        Compose | Assemble          the editor for the open entity or fragment, with its checks
             Graph                       what a file uses, or what uses it; entities fold their fragments
             Scene                       prim tree, variant sets and a Storm viewport
             Source                      the file as text

reads        fragment_types.json         at or above the content root
opens from   Explorer right-click        Open in workbench, Where used, New entity here, Assemble fragment
```

## Notes

- It writes only what an [[Entity file]] or a front door may hold, and refuses to save over anything it doesn't manage.
- Its checks follow [[Fragments]]: names, types allowed per tier, arcs, landing prims, slots, that an edit's base is the set the shot uses, and that the result composes.
- A fragment with one file is its own data. The workbench opens it read-only and never sends it to the assembler.
- Variant choices made in Scene go into the session layer. They change what you see, never a file.
- The viewport previews Karma-only materials in memory, by pointing Storm at each material's MaterialX surface. Nothing is written.
- `setup.bat` installs it without the viewport, and `setup_viewport.bat` with it. Either one adds the right-click entries.

## Open

- How it presents a large project with many assets and several authors.
