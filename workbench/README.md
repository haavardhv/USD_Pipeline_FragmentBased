# Workbench

One window for composing entities, assembling fragment front doors and looking at any USD file. It writes composition only, with one exception: a geo fragment's proxy file, which it can make from a render file (see Create proxy). This is a prototype, for getting a feel for the workflow.

It reads left to right, in the order you work:

1. **Project** (left): pick a file, on two tabs as C4D shares a panel between managers: **Entities** (assets, sets and shots, the things you open and compose) and **Fragments** (by type, the published data), as they are on disk. Opening a file from anywhere shows it on its own tab, and the tab is remembered. The filter works on both. **Go to file** (Ctrl+P) finds any file by a few letters of its name or folder (`column geo`).
2. **Stage** (middle): the open file, seen one way at a time. The header names the file (hover it for the path), its status and kind, goes **‹ back** and **› forward** through the files you've opened (Alt+← and Alt+→), and holds **Save** and **Revert**.
3. **Details** (right, hidden until you want it: `N`, the panel button at the header's right, or a click on the checks): whatever you picked on the stage, explained.

The stage's views (Ctrl+1 to Ctrl+4):

| View | Shows | Details (`N`) shows |
| --- | --- | --- |
| **Compose** / **Assemble** | the entity's composer, or the fragment's assembler (editable files only) | the checks, as Save would write the file, and the files it brings in |
| **Graph** | what the file uses, or what uses it | the picked file: publish record, what it uses and what uses it |
| **Scene** | the 3D viewport, with the prim tree and every variant set to explore on its right | the picked prim: variants and opinions |
| **Source** | the file as text | the file |

A file first opens in **Scene**, and after that, opening another file keeps the view you're in: if you're looking at the viewport, the next file opens in the viewport too, with the camera where it was (`F` or `Shift+A` frames it). It still starts a fresh view, with its own bounds and clipping, so nothing measured in the last file cuts this one off. Double-clicking a fragment folder in the project opens its front door in the view you're in; only **Assemble front door** (the right-click menu, or Explorer's) goes to the assembler. A file without that view falls back (a data file has nothing to compose, so it opens in Scene), and you stay where it put you: the next file opens there too. A texture has only its graph; after it, the next file goes back to the view you were in.

The project tree works with single clicks: click a file or entity to open it, click a folder to open or close it. Opening a folder, by a click or its arrow, closes the folders beside it, and a fragment folder also opens its front door (or its one file). The tree follows the open file too: the branch it's in opens and every other one closes (Assets, Sets and Shots stay open; on Fragments, opening a type closes the others), so a big project shows only where you are. Enter opens the picked row.

**One file at a time**, like a browser: opening a file replaces the open one, asking first if it has unsaved changes, and back and forward walk the files you've opened. To keep several open, tick **Keep files open in tabs** in the **⋯** menu at the top of the project.

Every view shows an editor's unsaved version, composed in memory: edit in Compose, press Ctrl+2 or Ctrl+4, and you see the result before anything is written. Read-only files (data files, textures, files outside the project) open on their graph.

Colour means two things only, as in usd-refgraph: **tier** (the colours the LOP networks carry in Houdini: purple asset, green set, yellow shot) and **status** (amber placeholder, blue production ready, green locked). **F1** (or the **⋯** menu) lists every key and what each colour means.

**The look** follows Cinema 4D 2026: dark strips for headers and fields, mid-grey panels, one muted indigo for what's active or selected, square-ish controls and dense rows. The window shows state, not instructions: what a control does is in its tooltip, the keys and colours are in F1, and the rest is in this manual. `theme.py` holds the palette and the stylesheet.

## Install once

Pick one. Both are for your Windows user only, and `uninstall.bat` removes either.

- **`setup.bat`**: everything except the 3D viewport. It creates a Python environment in `%LOCALAPPDATA%\EntityComposer\venv` with PySide6 and OpenUSD (`usd-core` from pip). It needs Python 3 installed and pip access to PyPI.
- **`setup_viewport.bat`**: everything, including the viewport. It downloads micromamba (a single-file conda package manager) from GitHub, then creates `%LOCALAPPDATA%\EntityComposer\viewenv` from conda-forge with Python 3.12, OpenUSD 26.08 with imaging and usdview, PySide6 and PyOpenGL, and ffmpeg for the render queue's greybox movies. That's about 380 MB to download and about 1.5 GB on disk. It needs no installed Python and no admin rights. Run it again to update.

Both add the same right-click entries to Explorer (`register.bat` writes them), pointing at whichever environment was set up last. Every entry opens the workbench; if it's already open, the file goes to that window instead of starting another.
- A **project file** (`<project>.mzproject`, beside `fragment_types.json`) opens the whole project with a double-click, like an Unreal `.uproject`: the project in the panel, the start page in the middle. It stands for `content/<project>/` by its own name and starts as `{}`. Make one with `Set-Content S:\2026\Alhambra\alhambra.mzproject '{}'`.
- **Open in workbench**, on any `.usda`, `.usdc` or `.usd` file.
- **Where used (workbench)**, on any `.exr` file.
- **New entity here**, on a folder, or on the empty space inside one.
- **Assemble fragment**, on a folder, or on the empty space inside one.

On Windows 11 the entries are under **Show more options**.

The scripts stay where they are. If this folder moves, run the setup again so the menu points at the new place.

## Use

Open a project with its `.mzproject` (double-click it, or pick it from **Recent**), and files from the project (click; right-click for more), with **Go to file** (Ctrl+P), from **Recent** on the start page, from Explorer, or by double-clicking any file on the stage or in the inspector: a card in the graph, a row in Uses or Used by, an opinion. Ctrl+click an `@asset path@` in Source to open it.

- **Saving.** **Save** (Ctrl+S) and **Revert** in the stage header act on the open file; each file saves on its own. Beside Save, **✕ 2** (red) or **! 1** (yellow) counts the errors that keep Save off and the warnings; click it for the checks. The title shows ● while there are unsaved changes, and opening another file or closing the window asks about them.
- **New entities.** Right-click `assets/<sub-folder>/`, `sets/`, `shots/` or `shots/<sequence>/` in the project (or in Explorer) and choose **New entity here**. It asks for a name and checks it as you type. In `shots/` itself, the sequence folder comes from the name: `kilo-0010` goes to `shots/kilo/`. Nothing is written until you save.
- **Front doors.** Double-click a geo fragment folder (or choose **Assemble front door**) to open the assembler, even when it has no front door yet. Double-clicking a single-file fragment folder (mtl, nodegraph, binding…) opens its one file instead; the tree lists that file by its own name.
- **The project tree.** The dot on the right of an entity is its status. Fragments carry none in the tree: the open file's status is in the header. Fragment types carry Houdini's icon for what they hold (mesh, material, light, camera…). Inside a fragment folder, files drop the fragment's own name (`damaged_proxy.usdc`), and the front door is marked as such.

### The composer

- **Fragment library** lists only the fragment types this kind of entity may use, from `fragment_types.json`. Double-click a fragment to add it. A geo, scatter, look or light rig folder that has data files but no front door yet is listed greyed, as **assemble first**: an entity can only reference its front door. Double-click it to assemble it there and then; when the assembler has something to decide (an error, or a default it would have to guess), it offers to open the folder in the assembler instead.
- **Composition** is the ordered list, strongest first.
  - In sets and shots, double-click **Lands on** to change where a referenced fragment lands. Defaults come from the registry: a placement named `set-alhambra-natural` in set `set-alhambra` lands on `/World/Environment/Natural`.
  - A shot also picks its set (always the weakest layer), its **camera** and its frame range. A shot has exactly one camera fragment, so it's picked under **Shot** rather than listed, and it always lands on `/World/Cameras/Main`: render settings and husk can name it without knowing the shot. A shot saved when cameras landed on a name of their own (`CamA`) shows an error until its camera is picked again.
  - **Variant selections** lists the variant sets the composed result offers, so you can choose, for example, `model = damaged`. That choice is saved in the entity, unlike the variant menus in the Scene view.
- The composer writes each landing prim's kind and, for a fragment whose `/Root` is an untyped container (placement, scatter, light rig), its type: `def Xform "Natural" (kind = "group")`. A camera's landing stays untyped, since its `/Root` is the Camera.
- Checks run on every change. The header says how they stand (click it to see them in the details panel). Save stays disabled while there are errors, and the **Source** view shows exactly what Save will write.

## Materials and bindings

An asset lists its geo and its look, the `binding` fragment. The binding fragment holds the material bindings, which point at named slots like `/Root/Mtl/Stone`, and fills each slot by referencing an `mtl` fragment there. An asset doesn't list `mtl` fragments itself, and the library doesn't offer them for assets.

The fragment ROP checks that a binding fills every slot it binds. The composer checks what crosses files, because both fail silently in USD:
- every bound slot holds a Material once composed
- every binding sits on a prim the geometry actually has (a stale binding is an error)

## Assemble fragment

Open a fragment folder (`_fragments/<type>/<name>/`) from the tree or Explorer. The assembler lists every data file in it, one row each. The values come from the existing front door, else the file's metadata, else its filename. **Filled from** shows which, and guessed rows are marked.

For each row, you set:
- whether the file is used
- its variant set and variant
- its purpose
- the prim it lands on under `/Root`

Below the table:
- **Default variants:** pick one per variant set. A default that was picked alphabetically is flagged.
- **Bounds:** recomputes `extentsHint` from the geometry, one pair per purpose as USD defines it, at the earliest time sample.
- **Opinions the assembler doesn't manage:** anything else in the existing front door, such as Houdini's root transforms, visibility and `__class__` inherit. It's kept by default. Unticking drops it, and the checks say what that means.

Checks:
- every used geo or scatter file's default prim is `/Root`, untyped and carrying nothing (where it lands follows from its purpose: `Geo/Render`, `Geo/Proxy`, or `Geo` without one; `/Root` itself, or `Render` and `Proxy` with kind group, for a scatter). Files published while the rule was a Scope root: run `untype_roots.py <content root>` once
- no two files land on the same prim in the same variant
- variants of one set load the same prims (a warning, so a shared proxy is possible)
- metadata that disagrees with a row, and filenames that don't match the pattern (warnings)
- the result composes

**Single-file fragments.** Only a fragment with data files beside it has a front door: geo (`<name>_geo_<variant>_<purpose>.usdc`), scatter (`<name>_scatter_<variant>_<purpose>.usdc`, payloaded onto `/Root`, or `/Root/Render` and `/Root/Proxy`), a binding with several looks (`<name>_binding_<look>.usda`) and a light rig with alternatives (`<name>_lightrig_<variant>.usda`, in `lightVariant`). Every other fragment (mtl, nodegraph, binding, lightrig, placement, camera, edit) is one file, `<name>_<type>.usda` or `.usdc`, and that file *is* the fragment's data. The workbench opens it read-only and shows it as it is on disk, references included (mtl-stone → mtlf-flakes). It never sends it to the assembler, which would rebuild it as an empty front door and drop what it references.

**Looks.** A binding folder with look files (`env-column_binding_clean.usda`, `env-column_binding_mossy.usda`) assembles like geo, with three differences, all from `variants` in `fragment_types.json`. Each file is a whole look, so it lands on `/Root` itself, inside its variant of `lookVariant`. The front door references it rather than payloading it. And there are no purposes or bounds, so those columns and the Bounds box are hidden. The checks warn when the looks bind different prims (usually a look that wasn't republished after the geometry changed). They also warn when `<name>_binding.usda` is still the one-file look from before there were looks, since saving writes the front door over it.

**Don't drop the root transform stack lightly.** When Houdini places an asset, it writes only `xformOp` values and relies on the asset root's own `xformOpOrder` to apply them. Rebuilding the copy's front doors without that order put the set's three fences at the origin, with no error. The assembler now warns by name when you're about to drop it.

## The graph

Drawn the way usd-refgraph draws it. Files flow left to right as a tree: every file has one parent, the layer that first brings it in, and sits in that parent's band, so a subtree is a run of rows. Arcs leave a card's right edge, run to a trunk in the gutter (one per arc kind, sublayers first) and turn into each child. A file brought in by several layers is drawn once, with a `2×` badge; its other arcs land beside the main one.

- **Cards** are tinted by tier (entities only). Front doors and entities have bright names, data files and textures step back. A missing file is a dashed red card with its name struck through. The dot is the status; the second line is the kind and the artist.
- **Lines** are one grey, told apart by rhythm: sublayer the one solid line, reference long dashes, payload short dashes, texture a faint stipple. A line to a missing file is red.
- **Hover** a card to light everything it reaches and everything that reaches it.
- **What it uses / What uses it** turns the tree around. The second reads every layer in the project once, then only what changes.
- **Navigating** works like usd-refgraph: drag empty space (left or middle button) to pan, one to one with the pointer, and let go to throw it: it glides on and eases to a stop, and it can't be thrown out of sight. The **wheel** zooms about the pointer (12 % to 260 %), **Shift+wheel** pans. **F** frames everything, **+** and **−** zoom, **0** goes back to 100 %; the readout in the corner does too when clicked. Moves animate with a spring you can grab mid-flight. **Drag a card** to move it with everything hanging off it (**Alt**: the card alone); its wires follow. A new file starts framed.
- **Fragments** (off by default) folds fragments away. The graph then shows entities, and the opened file's own first level: a set's light rig and placement, an asset's geo and look. What sits between two entities is folded into one wire, and its tooltip names the files it runs through. An entity with folded files shows **▸** and how many; **click it** to unfold everything it pulls in, down to the next entities, which stay folded. Click again to fold it. One entity is unfolded at a time: clicking another folds the previous one, unless the new one sits inside it, so you can unfold your way down. A file several entities share is drawn once. With Fragments on, everything is shown.
- **Textures** and **Missing** (with its count) filter the graph. An **arc chip** isolates that kind: only what it brings in, with the path to each. Click it again for everything.
- The graph opens on the file at a readable size. The wheel zooms, dragging pans, **Fit** (or F) frames it all.

## The scene

The viewport on the left and the prim tree on the right, with the variant sets under the tree for a single asset's files.

**The tree** is styled like Houdini 22's Scene Graph Tree:
- Each prim has the icon Solaris gives its type. On an Xform, a Scope or a typeless prim with a kind, the kind's stars stand in.
- The name's colour says what the prim is: **light blue** an instanceable prim, **dark blue** a prim inside an instance, **yellow** a loaded payload, **orange** an unloaded one, **green** another composition arc (a reference, inherit or specialize). Bold and italic say whether a payload is loaded: bold when it is, bold italic when not, on whatever colour the prim has. A deactivated prim is italic. Hover a row for the details.
- Columns as in Houdini: **Primitive Type**, **Children** (how many) and **Kind**, in the name's colour, on rows of alternating shade. A kind the model hierarchy doesn't allow shows red as **! kind**: a component or group whose parent isn't a group. Hover it for why. Only entities are checked: a fragment's `/Root` has no kind by design, so its hierarchy is only whole in the entity it lands in. They start narrow, so the names get the room; drag a column wider, or right-click the header to hide **Primitive Type**, **Children** or **Kind** (remembered). Rows are compact, as in Houdini, so deep names fit.
- **Turn off and isolate**, as in Houdini's Scene Graph Tree: the power button on a row turns the prim off, hiding it in the viewport, and the star isolates it, so the viewport shows only starred prims. The tree doesn't change: every prim stays listed. Star as many as you like. Lights stay on while isolating, so the lighting holds. Both are for looking only: they live in the stage's session layer, are kept per file while the workbench is open, and are gone when it closes. Nothing is written to a file. Click the power icon in the column header to turn every prim back on, or the star icon to clear every star. Nothing above the tree changes as you toggle, so the rows stay put. Prims inside an instance have no buttons, since nothing can be changed there.
- Variant sets follow the name as pills with their selection. On a narrow tree the pill drops its text.
- A file opens as usd-refgraph opens it: everything expanded except materials and any component below the top of the stage. An asset opens whole; a set or shot opens as its list of assets. **Expand all** and **Collapse all** sit above the tree, and **Payloads** turns payload loading off for a heavy shot.
- Click empty space below the rows to pick nothing: the details and the viewport's highlight clear too.
- **Legend**, above the tree, like Houdini's Show Legend: what each colour and style means, under the tree. Remembered.

**Variants** (only for a single asset's files: an asset entity, and fragments of a type that lands on an asset, such as geo and binding, or on nothing, such as mtl. A set, a shot and the fragments that land in them, such as placement, scatter and light rigs, have already chosen their assets' variants) lists every variant set in the stage, prims inside instances included, with a menu and **‹ ›** to step through the variants. Choices go into the session layer: they change what you see, never a file, and they survive edits in the composer. A blue dot marks a set you've changed; **Reset** puts them all back to what the files say. To keep a choice, set it in Compose's **Variant selections**.

**The viewport** is usdview's own (Storm), after `setup_viewport.bat`; without it, its side explains this and the tree and variants still work. It's for looking, and it's laid out like Blender's 3D viewport:
- **The header**, left: **View** (Frame All `F` or `Shift+A` as in Houdini, Frame Selected `.`, Orthographic `5`, the viewpoints Front `1`, Right `3`, Top `7` and their opposites, Camera Mask, and Orbit at Pointer), the **camera** (the free camera or any camera in the stage; orbiting from a scene camera leaves it for a free camera at the same spot, with the default 60° field of view), the **purpose** (proxy, render or guide, one at a time; geometry with no purpose always shows), and what a **Ctrl+click picks**: the **Prim** hit, or the nearest **Subcomponent**, **Component**, **Group** (an assembly counts) or **Assembly** above it. A hit inside a native instance picks the instance. A hit inside a point instancer's prototype picks that one instance: its box shows it, untinted, since Storm can't tint one point instance alone (in OpenUSD 26 it ignores the instance index and would tint every copy). Picking the prototype in the tree tints every copy, because that is what the prim is. The choice is remembered.
- **The header**, right: **Overlays** (on or off; its arrow: Wireframe `W`, Bounding Box, Axes, Cameras, Lights, Grid, Selection Highlight) and **Shading**: wireframe, solid (the default grey) or material. Its arrow: Scene Lights (off by default, because lights set up for Karma often render black in Storm) and Backface Culling.
- **Its keys**: the ones on the header's menus (`W`, `F`, `.`, `5`, `1`, `3`, `7`) work wherever you last clicked, as long as the Scene view is open; in a text or number field they type. So do `Space` and `Shift+Space`, when there's a timeline. The arrows need a click in the viewport first, because they move through a tree's rows. A click leaves the camera you're looking through as it is; only a drag or the wheel goes to the free camera.
- **Material shading** draws what Storm can read: a material's preview (`outputs:surface`, a UsdPreviewSurface) or its MaterialX (`outputs:mtlx:surface`), through all-purpose or preview bindings. Storm never reads Karma's `outputs:kma:surface`, so a material made only for Karma would be grey. For those, the viewer finds the MaterialX surface shader Karma's output leads to and connects it for Storm, leaving out what sits inside node graphs (Karma-only layers such as flakes, and Karma's own nodes). It does that in the material's own layer, in memory, because materials inside instances can't be edited from the stage, and takes it out when you leave Material shading or open another file. Nothing is saved. Displacement isn't drawn.
- **The timeline**, under the view, for a stage with a frame range (a shot, an animated camera), laid out like Cinema 4D's: the ruler across the whole width, and under it the transport and the fields. The transport: first frame `Shift+←`, previous `←`, play backwards `Shift+Space`, play `Space`, next `→`, last `Shift+→`. Click or drag the ruler to scrub, or use the wheel over it to step. The ruler shows **keys** (yellow) where the picked prim has time samples, or, with nothing picked, the camera you're looking through; `↑` and `↓` jump between them. To the right: the frame, and the playback range, which starts as the stage's range, turns yellow when changed and is never saved. The last button shows the frame rate, and its menu has **Real Time** (the default: plays at the stage's rate and skips frames when drawing can't keep up), **Every Frame**, **Loop** and **Reset Range to Stage**. While playing it shows how fast the view really draws, in yellow when frames are being skipped. Playback stops when you scrub, switch views or open another file.
- **Looking through a camera** shows its film gate: the whole gate always fits the view, outlined, and what lies outside it is dimmed, so the framing is the camera's aspect ratio whatever the viewport's shape. **View ▸ Camera Mask** switches between **Dim** (the default), **Opaque** (only what the camera sees) and **Off** (the view filled, cropping the gate when the view is narrower than it). The gate is the camera's aperture: for the render to match, the render settings' resolution needs the same aspect ratio.
- **Cameras** are drawn as Houdini draws them: lines from the camera to its film rectangle, with a triangle on top for up, at the current frame. The film's long side is 1 m, smaller in a small scene. The camera you're looking through isn't drawn, nor are inactive or invisible ones, and a picked camera is blue. Storm doesn't draw cameras itself, and usdview's own guides draw the whole clipping range, which for a USD camera reaches a million units. The guides can't be Ctrl+clicked: pick a camera in the tree.
- **Lights** are drawn the same way (`light_guides.py`), in yellow, and blue when picked in the tree. Rectangle, disk, sphere and cylinder lights have their real size, with an arrow where a rectangle or disk points. The rest has a set size, like the cameras: a spotlight's cone, a distant light's parallel arrows, a dome's half sphere (Karma's sky dome too), and a small star for a point light or a type the viewer doesn't know. Lights inside instances are drawn; those in a point instancer's prototypes aren't, nor are inactive or invisible ones. A mesh light is its mesh. This only shows where the lights are: **Shading ▸ Scene Lights** lights the scene with them.
- **The grid** lies on the floor through the origin and runs to the horizon, as Houdini's does: one-unit cells, every tenth line brighter, the X axis red and the other floor axis blue. It doesn't follow the stage's size: tenths fade in as you zoom close, tens and hundreds as you pull back. What stands on it hides it.
- **What's picked** gets a soft warm tint (usdview's is solid yellow; **Selection Highlight** turns it off) and its bounding box. Nothing picked, no box. Storm can't draw an outline through usdview's Python, so a tint it is.
- **The round buttons** at the top right: drag to zoom, drag to pan, perspective or orthographic, frame all.
- **Drag** to orbit, **Shift-drag** or **middle-drag** to pan, **right-drag** or the **wheel** to zoom. usdview's Alt combinations still work. **Ctrl+click** picks a prim, at the level chosen in the header: it's selected in the tree, and the details panel (`N`) explains it. Picking in the tree highlights it in the view. A click on empty space, with or without Ctrl, picks nothing.
- **Orbit at Pointer** (on by default) works like Blender's Auto Depth and Zoom to Mouse Position: orbiting turns about the surface under the pointer, zooming moves towards it, and panning keeps it under the pointer. Over empty space, orbit uses the camera's centre and zoom the point under the pointer at that depth.
- **Clipping** follows what's in view: the near and far planes come from the scene's bounds, grown to take in the camera and light guides, and the closest surface, and framing scales to the scene, so a 2 cm object frames as closely as a set. Framing uses the geometry alone. The bounding box follows the selection and the variant shown. Another file gets its own bounds and clipping, even when it opens from the same spot.
- It follows edits while keeping the camera. It's a GL preview, not Karma: MaterialX looks approximate. Its bounding box hugs what's drawn (`bounds.py`, which the assembler uses for `extentsHint` too): each mesh's points are taken to world space, so a rotated mesh gets a tight box, where USD's own bounds wrap its rotated extent box and grow. An unloaded payload counts with its `extentsHint`, and past 50,000 meshes and instancers the box falls back to USD's bounds. Framing uses the same box.

The details panel (`N`) lists the picked prim's **opinions**: every layer with something to say about it, strongest first, each with the Houdini icon of the arc that brought it in. Arcs that reach the prim without saying anything are listed below.

## Source

The file as text, highlighted. For an editor it's exactly what Save will write. A binary `.usdc` is shown converted to text, with a note saying so. **Wrap** and **Copy** sit above it; Ctrl+click an `@asset path@` to open that file.

## What it will and won't do

It writes only what an entity file is allowed to hold:
- name and kind
- the ordered fragment list
- landing prims
- the set and the frame range, for shots
- variant selections

Anything with a transform, a light value or a mesh is a fragment, and fragments are made in Houdini.

When it opens a file that holds anything else, it reports the content as unmanaged and refuses to save, so nothing is ever dropped silently.

Checks it runs:
- Names follow the filename grammar and the tier's naming rule.
- Every fragment exists, is allowed for this tier, and enters the stage by the arc it declares.
- Referenced fragments land on `/Root` (assets) or under `/World` (sets and shots).
- An edit's `fragment_base` matches the set the shot uses.
- Landing prims of placement, scatter and light rigs get `kind = "group"` (`landing_kind` in the registry), so the model hierarchy runs from `/World` down to the assets.
- The file wasn't changed on disk after it was opened.
- The result composes without errors.

In a shot, prims the set already defines are written as `over`, so a shot never retypes the set's `/World/Lighting` or anything else.

## Create proxy

Right-click a geo render file in the project and choose **Create proxy…**, or a geo fragment folder and **Create proxies…** for every render file in it. The render file opens in Scene with the Create proxy panel above the prim tree, and the viewport shows the proxy its settings make. Every change is previewed; nothing is written into the project until **Save** (**Replace**, when there is a proxy already), which publishes the very file you were looking at, beside the render file: `<name>_geo_<variant or default>_proxy.usdc`.

- **Compare** with the viewport's purpose menu: the preview lands the render file and the proxy as the front door will, on `Geo/Render` and `Geo/Proxy`. `W` shows the wireframe.
- **File**, for a folder: which render file is previewed. The settings are for all of them. **Save** writes the one shown, **Save all** every one.
- **Method**:
  - **Decimate**: triangles, collapsed until **Keep** is reached (quadric edge collapse, `fast-simplification`). Close to the shape at any count, and about a second on a million triangles.
  - **Quad remesh**: new, even quads over the shape, with QuadriFlow in the Blender that's installed (the newest in `Program Files\Blender Foundation`, or the `blender.exe` that `MZ_BLENDER` names; without one the method is greyed out). It takes from a few seconds to a minute, and fine detail goes sooner than with Decimate. **Follow sharp edges** lines the quads up with them. The count is a target, and open or many-pieced meshes land below it. Meshes under 100 triangles are left as they are, and so is one QuadriFlow refuses (it needs a manifold mesh), which the panel says.
  - **Un-subdivide**: takes **Levels** of subdivision back out. On a mesh that was subdivided it gives back the mesh from before, exactly, triangulated quads included. On any other mesh, such as a scan or a voxel remesh, it's approximate, marked so in the panel: it follows the rows of quads where there are any, and stops at somewhere between a quarter and a half of the triangles, however many levels you ask for.
- **Keep**: the share of the render file's triangles to keep (10% to start with). A quad counts as two.
- **Keep open edges in place**: for open meshes, like a cloth or a terrain patch.
- **One mesh for the whole file** (on by default): every mesh becomes one `ProxyMesh` under `/Root`, the lightest to draw. Off keeps the render file's hierarchy and makes each mesh lighter in place, and leaves out hidden meshes and guides.
- **Normals**: **Flat** writes none, and USD draws such a mesh faceted. **Smooth** writes them, with edges that turn more than the angle kept sharp; 180° smooths everything.

Previews are built in a process of their own, into a temporary folder. A new change stops the build it replaces, and Cancel, or opening another file, drops the panel and its previews.

Point instancers are kept either way, with their instance data (animated too), and each prototype is made lighter: with one mesh on, each prototype becomes one `ProxyMesh`. The instances aren't baked out, so a fence of 32 pieces stays 32 instances of one light piece.

Only the shape and its normals are kept: no UVs, primvars or material slots, since a proxy is drawn in the viewport, not rendered. The file is published like the ROP's and the Blender exporter's, through `fragment_publish.py`: the same checks, and the same tags, with purpose `proxy`, the render file's variant, and where it came from. The proxy is built in memory and written only when it is whole, so a failure leaves nothing behind. It replaces an existing proxy. Assemble the fragment afterwards to use it; the workbench offers to.

## Tests

```
"%LOCALAPPDATA%\EntityComposer\viewenv\python.exe" tests\run_tests.py S:\2026\Alhambra
```

Give it the project folder, the one holding `fragment_types.json`. It copies the project's USD files to a temporary folder and runs about 190 checks against the copy, offscreen, in a little over a minute: every file in every view, navigation and variants, the scene tree with turn off and isolate, and Create proxy: every render file in both modes, the normals, un-subdivide, quad remesh on the three smallest render files (with the installed Blender), and the panel. Offscreen has no viewport, so what the viewport draws isn't tested. It exits 1 when a check fails, and lists the failures at the end. The project itself is only read.

## Files

- `entity_model.py`: reading, checking and writing entity files. No GUI, so it can be tested and used by scripts.
- `light_guides.py`: which lights the viewport draws, and the lines that draw them.
- `bounds.py`: bounds from the geometry's points, for the viewport's box and the front door's `extentsHint`.
- `fragment_model.py`: the same for fragment front doors.
- `proxy.py`: Create proxy, without the panel: `create(project, render file, Settings(…))` for scripts. It needs `fast-simplification` (setup installs it) and `fragment_publish.py` from `houdini/src/mz_fragment_rop` in the repository.
- `proxy_mesh.py`: its mesh work: decimate, quad remesh, un-subdivide, smooth normals. `quad_remesh_blender.py` is the part that runs inside Blender.
- `proxy_panel.py`: its panel and preview. `proxy_worker.py` is the process that builds the previews.
- `untype_roots.py <content root>`: clears the type on `/Root` of every geo and scatter data file published while the rule was a Scope root, then checks that every entity composes the same. `--dry-run` lists them first. Run it with Houdini and usdview closed.
- `rename.py`: renames a fragment, an entity or prims in one layer, and re-points every path in the tree that refers to them. Used by scripts for now; not in the workbench yet.
- `dependency_model.py`: what a file uses and what uses it, and a prim's arcs and opinions. No GUI.
- `workbench.py`: the window: project tree, back and forward, optional tabs, start page, Go to file, and handing files to an already-open window.
- `theme.py`: the look: the palette and stylesheet after Cinema 4D 2026, and every colour that means something (tiers, fragment types, statuses, arcs, checks).
- `editors.py`: the composer, the assembler and the read-only page, behind one interface the window, the stage and the inspector use.
- `stage.py`: the stage: header, view switch, and keeping the views in step with the open file.
- `graphview.py`: the graph (a port of usd-refgraph's layout).
- `sceneview.py`: the prim tree and the variants panel.
- `sourceview.py`: the text view.
- `inspector.py`: the inspector.
- `icons/app/`: the icons of the workbench and the render queue: the Myreze logo on a stack of layers. `build_app_icons.py` draws them; change it there and run it again.
- `icons/houdini/`: SideFX's Scene Graph Tree and LOP icons, copied from usd-refgraph. They're SideFX's artwork, for use in the studio under the Houdini licence.
- `viewport.py`: the viewport: usdview's StageView, with plain-drag navigation and one purpose at a time.
- `tests/run_tests.py`: the tests above.
- `conda_env.py`: lets the tools run from the conda environment without activating it.
- `entity_composer.py`: the entry point the right-click entries run. It starts the workbench.
- `setup.bat`, `setup_viewport.bat`, `register.bat`, `uninstall.bat`: the install.
