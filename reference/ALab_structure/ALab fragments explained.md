# ALab fragments, explained

A companion to `ALab vs USD Pipeline.md`. It covers only the fragment system, built up one step at a time. Every example is a real file under `Netflix_Demo_Project/ALab`.

---

## 1. The idea in one sentence

**An entity says *what something is*. A fragment holds *data someone published*. A domain layer is a short note on the entity that says "for this department, use that data."**

In our pipeline the block file is both the slot and the data: `char-robot_model.usdc` *is* the meshes. ALab splits that into two files in two places:

- The **slot** is the domain layer. It lives in the entity's folder and is about three lines long.
- The **data** is the fragment. It lives in a separate library, `fragment/`.

---

## 2. Three kinds of file

```
entity/books_encyclopedias01/
│
├── books_encyclopedias01.usda               ENTITY FILE
│     sublayers the three domain layers below
│
├── modelling/books_encyclopedias01_modelling.usda    DOMAIN LAYER ──┐
├── surfacing/books_encyclopedias01_surfacing.usda    DOMAIN LAYER ──┼─┐
└── preview/books_encyclopedias01_preview.usda        (holds its own │ │
                                                       card textures,│ │
                                                       no fragment)  │ │
                                                                     │ │
fragment/                                                            │ │
├── geo/modelling/books_encyclopedias01/    FRAGMENT  ◄──references──┘ │
│     the meshes, in several versions (techvars)                       │
└── look/surfacing/books_encyclopedias01/   FRAGMENT  ◄──references────┘
      materials, bindings, textures
```

| File | Where | What it holds | Size |
|---|---|---|---|
| Entity file | `entity/<name>/<name>.usda` | The sublayer list, kind, `assetInfo`, the inherits and specializes arcs | Small |
| Domain layer | `entity/<name>/<domain>/<name>_<domain>.usda` | One `references` line per fragment | Tiny |
| Fragment | `fragment/<type>/<domain>/<name>/` | The actual data, often behind payloads | Anything |

The whole modelling domain layer for the books:

```usda
#usda 1.0
( defaultPrim = "root" )

def "root" (
    prepend references = @../../../fragment/geo/modelling/books_encyclopedias01/geo_modelling_books_encyclopedias01.usda@
)
{
}
```

The reference names no prim path, so USD uses the fragment's `defaultPrim`, which is `root`. **The fragment's `/root` lands on the entity's `/root`.** Every fragment in every domain layer lands on that same `/root`, and their opinions merge:

```
                   entity /root
                        ▲
      ┌─────────────────┼──────────────────┐
  surfacing          modelling           preview
  (look fragment)    (geo fragment)      (card textures)
  adds /root/MATERIAL adds /root/GEO      adds model:cardTexture*
  binds /root/GEO
```

This only works because every fragment uses the same generic paths: geometry always goes in `/root/GEO` and materials in `/root/MATERIAL`. The look fragment binds to `/root/GEO` without knowing which asset it will land on.

---

## 3. A fragment's address is its folder path

A fragment is identified by three things: its **type**, its **domain** and its **name**. Inside it, the data is split by **techvar**, then by **asset**. The folders follow that order exactly:

```
fragment / geo      / modelling / books_encyclopedias01 / render_high / mesh / geo_modelling_books_encyclopedias01_render_high_mesh.usd
           TYPE       DOMAIN      NAME                    TECHVAR       ASSET
```

You can see the same address in an internal Netflix URI that survives in `docs/src/pages/nasSpecific.md`:

```
ark:/…/LIBRARY(fragment)/FRAGTYPE(geo)/DOMAIN(modelling)/FRAGMENT(furniture_workbench01)/TECHVAR(baked_data)/ASSET(texture)?version=13
```

So, reading a fragment folder from left to right:

- **Type** is what kind of data it is: `geo`, `look`, `perfrig` (a rig), `alfro` (fur), `geocache`, `fxcache`, `lightrig`, `assembly`, `breakdown` and so on. The release has 21 types.
- **Domain** is the department that made it: `modelling`, `surfacing`, `rigging`, `animbase`, `lighting` and so on.
- **Name** is usually, but not always, the entity's name.
- **Techvar** is one technical version of the data: `render_high`, `display_high`, `pose`, `base` and so on.
- **Asset** is the file type: `mesh`, `texture`, `binding`, `rig`, `cache` and so on.
- **`?version=13`** is the published version. The release drops versions and keeps only the delivered one, but internally every fragment is versioned on its own.

The top `.usda` of a fragment, for example `geo_modelling_books_encyclopedias01.usda`, is the fragment's front door. It holds the `geo` variant set, with one variant per techvar, and each variant payloads that techvar's file. The comparison doc covers techvars in §3.3.

---

## 4. Why add the extra hop

Without fragments, the modelling layer could hold the meshes itself, as ours does. ALab adds the hop for four reasons, and the release shows each of them.

### 4.1 Two entities can share one piece of data

`electronics_wire_spool04` has no geometry of its own. Its modelling layer points at spool**01**'s geo, but its surfacing layer points at its **own** look:

```
entity/electronics_wire_spool04/
├── modelling/…_modelling.usda  → fragment/geo/modelling/electronics_wire_spool01/   (shared)
└── surfacing/…_surfacing.usda  → fragment/look/surfacing/electronics_wire_spool04/  (its own)
```

So spool04 is "spool01 with a different paint job." It is still a full entity, with its own name, kind and card textures, and it can be placed and selected on its own. If modelling fixes spool01's geometry, spool04 picks up the fix with no republish. ALab's docs call this **surfacing variations**, and their diagram is in `docs/public/fragment_sharing.svg`.

The same pattern is used for spool05 and 06, three of the choko leaves, a paper prop, and `jar_filling`, which fills three different jars.

### 4.2 One department slot can pull in several fragments

A domain layer isn't limited to one fragment. The stoat body's surfacing layer pulls in six:

```usda
def "root" (
    prepend references = [
        @…/fragment/look/surfacing/stoat_body01/look_surfacing_stoat_body01.usda@,
        @…/fragment/alfro/surfacing/stoat_body01/alfro_surfacing_stoat_body01.usda@,
        @…/fragment/alfro/surfacing/stoat_tail01/alfro_surfacing_stoat_tail01.usda@,
        @…/fragment/alfro/surfacing/stoat_base01/alfro_surfacing_stoat_base01.usda@,
        @…/fragment/alfro/surfacing/stoat_tongue01/alfro_surfacing_stoat_tongue01.usda@,
        @…/fragment/alfro/surfacing/stoat_uvula01/alfro_surfacing_stoat_uvula01.usda@
    ]
)
```

That is one look plus five fur grooms. Each is published, versioned and fixed separately, and possibly by different artists. On the entity they all appear as "the surfacing department's contribution."

### 4.3 Swapping data means editing one line

To try another look, change the fragment the surfacing layer points at. The meshes, textures and caches stay where they are. In a pipeline where blocks hold the data, you would republish the block.

### 4.4 Entities can contain entities without any entity file pointing at another

Entity files and domain layers **never** reference other entities directly. I checked: none of them do. When one entity needs to contain others, a fragment does it. Only two fragment types point back at `entity/`:

| Fragment type | What it does | Example |
|---|---|---|
| `assembly` | Places entities inside an environment, a character or a prop. This is set dressing. | `fragment/assembly/assembly/alab_set01/`, and the stoat's body, outfit and backpack |
| `breakdown` | Places everything in a shot: the set, the characters, the camera and the skydome | `fragment/breakdown/assembly/shot/`, which references `entity/alab_set01/alab_set01.usda`, `entity/stoat01/stoat01.usda` and others |

So the chain always alternates:

```
entity mk020_0281                       (the shot)
 └ assembly domain layer
    └ fragment breakdown/assembly/shot
       └ entity stoat01                 (the character)
          └ assembly domain layer
             └ fragment assembly/assembly/stoat01
                └ entity stoat_body01   (one part of the character)
                   └ modelling domain layer
                      └ fragment geo/modelling/stoat_body01   ← the data; the chain ends here
```

The data at the end of the chain is always a fragment, and links between entities always go through a fragment. The set dressing is therefore a published, versioned piece of data like any other. The assembly step can republish the dressing without touching the set entity.

---

## 5. The rules, in one table

| | Points at | How |
|---|---|---|
| Entity file | Its own domain layers | `subLayers` |
| Domain layer | Fragments | `references`, usually. Shot FX caches are sublayered so they can override anything in the shot. |
| Most fragments | Their own techvar files | `payload`, inside the `geo` variant |
| `assembly` and `breakdown` fragments | Other entities | `references` |
| Anything | Another entity's domain layer | Never |

---

## 6. Shots work the same way

A shot is just another entity (`entity/mk020_0281/`), and its domain layers reference shot-specific fragments. The names change in one way: the fragment folder is named after what it is *for*, and its files carry the shot name as a prefix.

```
entity/mk020_0281/animbase/…            → fragment/geocache/animbase/remi/…
entity/mk020_0281/layout/…              → fragment/cameracache/layout/camera01/…
entity/mk020_0281/edit/…                → fragment/shotrange/edit/shot/…, fragment/audio/edit/music/…
entity/mk020_0281/charfxcache/…         ⇒ fragment/fxcache/charfxcache/stoat_alfro/mk020_0281_fxcache_charfxcache_stoat_alfro.usda
                                          (⇒ = sublayered, not referenced)
```

`geocache/animbase/remi` means "the animation department's geometry cache of the character Remi in this shot." A fragment's name doesn't have to match the entity that uses it.

---

## 7. The same idea in our terms

Our robot today:

```
assets/char-robot/
├── char-robot.usda            sublayers lookdev, model
├── char-robot_lookdev.usdc    the materials themselves
└── char-robot_model.usdc      the meshes themselves
```

The same robot built the ALab way, with a damaged version added (made-up paths, for illustration only):

```
assets/char-robot/
├── char-robot.usda
├── char-robot_lookdev.usda    references  library/look/lookdev/char-robot/
└── char-robot_model.usda      references  library/geo/model/char-robot/

assets/char-robot-damaged/
├── char-robot-damaged.usda
├── char-robot-damaged_lookdev.usda  references  library/look/lookdev/char-robot-damaged/
└── char-robot-damaged_model.usda    references  library/geo/model/char-robot/      ← shared
```

What we would gain:

- Shared data, as in §4.1.
- A block that combines several separately published pieces, as in §4.2.
- One-line swaps, as in §4.3.

What it would cost:

- An extra file to open for every question of the form "where does this prim come from?"
- A second library to name, version and clean up.
- Generic prim paths such as `/root/GEO` inside the data, which is the opposite of our PascalCase asset roots, so that any data can land on any asset.

---

## 8. How much ALab actually uses it

I counted every fragment that an entity's layers reference:

- **744** fragments are referenced from entities.
- **7** of them are used by more than one entity.

So in this release, 99 % of fragments belong to exactly one entity, and the domain layer is just a pointer to "my own data, stored elsewhere." The structure is there for the cases where sharing pays off, such as look variations, crowds and shared rigs. Mostly it buys consistency: every department publishes in the same way, and the pipeline tools only need to understand one shape.

That is why the comparison doc ends with "hold off on the fragment library" for us. The idea is worth understanding and keeping in mind. It starts to pay for itself once assets begin sharing data.

---

## 9. ALab's own diagrams

These are in `Netflix_Demo_Project/docs/public/`. Open them in a browser:

| File | Shows |
|---|---|
| `entities.svg` | What counts as an entity |
| `fragments.svg` | What counts as a fragment |
| `character.svg` | A character entity with its domain layers pointing at fragments |
| `fragment_sharing.svg` | Two entities sharing geo and rig, each with its own look |
| `environment.svg` | An assembly fragment populating a set |
| `shot.svg` | A shot: the breakdown plus shot-specific fragments |
| `ALab_comp_arc.svg` | Their full internal composition diagram |

## 10. Try it

```bash
cd Netflix_Demo_Project/ALab

# The slot: three lines
cat entity/electronics_wire_spool04/modelling/electronics_wire_spool04_modelling.usda

# The data it points at, which belongs to a different entity
usdview fragment/geo/modelling/electronics_wire_spool01/geo_modelling_electronics_wire_spool01.usda

# The finished entity: spool01's shape with spool04's look
usdview entity/electronics_wire_spool04/electronics_wire_spool04.usda
```

In usdview, select `/root/GEO`. The **Composition** tab lists each layer that contributes, which makes the entity → domain layer → fragment → techvar path visible.
