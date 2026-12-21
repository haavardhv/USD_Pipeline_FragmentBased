---
type: tool
status: draft
summary: The desktop tool that writes entity files and fragment front doors, and inspects any USD file.
---

# Workbench

One window for composing entities, assembling fragment front doors and looking at any USD file. It writes composition only, with one exception, a geo fragment's proxy file: data comes from Houdini and Blender. Its source and its full manual are `workbench/` in the repository.

## Structure

```
writes       entity files                the entity composer: fragments, their order, landing prims,
                                         a shot's set and frame range, variant selections
             front doors                 the fragment assembler: variant sets, arcs, purposes, extentsHint

views        Compose | Assemble          the editor for the open entity or fragment, with its checks
             Graph                       what a file uses, or what uses it; entities fold their fragments
             Scene                       prim tree, variant sets and a Storm viewport with a timeline
             Source                      the file as text

reads        fragment_types.json         at or above the content root
             proxies                     Create proxy: a geo render file made into its proxy file,
                                         previewed, then published through the same checks as the ROP
scripts      rename.py                   a fragment or entity renamed, every path to it re-pointed
             untype_roots.py             clears the type on old geo and scatter data roots
opens from   a project file              <project>.mzproject, double-clicked: the whole project
             Explorer right-click        Open in workbench, Where used, New entity here, Assemble fragment
```

## Notes

- It writes only what an [[Entity file]] or a front door may hold, and refuses to save over anything it doesn't manage.
- A shot's camera is a slot, picked like its set: exactly one camera fragment, always landing on `/World/Cameras/Main`. Which types are slots is `slots` in `fragment_types.json`.
- Its checks follow [[Fragments]]: names, types allowed per tier, arcs, landing prims, slots, that an edit's base is the set the shot uses, and that the result composes.
- A fragment with one file is its own data. The workbench opens it read-only and never sends it to the assembler.
- A geo or scatter folder with data files and no front door is listed in the composer's library as not assembled, and can be assembled from there. An entity can only reference a front door.
- A binary layer (`.usdc`) has no Source view.
- Create proxy keeps only the shape: one mesh by default, or the render file's hierarchy. No UVs or material slots: a proxy is drawn, not rendered. Point instancers stay instancers, with each prototype made lighter: the instances aren't baked out.
- It has three methods: decimate to a share of the triangles, quad remesh (QuadriFlow, in the installed Blender) and un-subdivide, exact only on a mesh that was subdivided. Normals are flat, with none written, or smooth up to an angle.
- Its settings are previewed in the viewport beside the render geometry, by purpose. Nothing is written into the project until Save, which publishes the file that was previewed.
- The Scene tree is styled like Houdini's Scene Graph Tree, and opens like usd-refgraph's: an asset whole, a set or shot as its list of assets. Variants are explored only for a single asset's files: an asset, and fragments that land on an asset or on nothing. A set, a shot and the fragments landing in them (placement, scatter, light rig, camera, render) have already chosen them. A Legend toggle lists what the tree's colours mean, as Houdini's Show Legend does.
- The project panel has two tabs, Entities and Fragments, and shows the open file on its own. It opens only the branch of the open file, and the graph unfolds one entity at a time.
- Variant choices made in Scene go into the session layer. They change what you see, never a file.
- The Scene tree sits right of the viewport, with compact rows so deep names fit. Its Type, Children and Kind columns can be hidden from the header.
- Each prim in the Scene tree has Houdini's power button (turn off) and star (isolate; several at once). Both hide prims in the viewport only, through visibility in the session layer, so the tree keeps every prim. Lights stay on while isolating. They last for the session, per file, and are never saved. The power and star headers clear their column.
- The viewport's timeline plays a stage's frame range in real time, skipping frames when drawing is slow, or every frame. Its playback range is for looking only and never saved. It shows the time samples of the picked prim, or of the camera looked through, as keys.
- A file opens in Scene first, then in the view you're in; a fallback (a read-only file has no Compose) becomes where you are. Another file opened from the viewport keeps the camera but gets a fresh view with its own bounds and clipping.
- The viewport has a floor grid without end, one-unit cells whatever the stage, as Houdini's. What's picked is tinted softly and boxed; nothing picked, no box. A click on empty space picks nothing. A point instance picked in the view is that one instance, boxed and untinted: Storm in OpenUSD 26 can't tint one point instance alone. Frame all is `F` or Houdini's `Shift+A`.
- The project panel shows entities' status as a dot; fragments show none there.
- The viewport draws scene cameras as guides, as Houdini does. Storm draws none. Looking through a camera fits its film gate in the view and dims the rest, so framing follows the camera's aspect ratio.
- It draws the stage's lights as guides too, in yellow: area lights at their real size, the rest at a set size. Showing them is separate from lighting the scene with them.
- The viewport previews Karma-only materials in memory, by pointing Storm at each material's MaterialX surface. Nothing is written.
- The window shows state, not instructions: tooltips, the F1 help and the README explain it. The look follows Cinema 4D 2026.
- `setup.bat` installs it without the viewport, and `setup_viewport.bat` with it. Either one adds the right-click entries.
- `workbench/tests/run_tests.py <project>` checks it against a copy of a real project tree.

## Open

- How it presents a large project with many assets and several authors.
