# ALab vs our USD pipeline

A study of how Netflix Animation Studios' ALab (DPEL release, structure v2.3.0 plus the v2.2.0 packages) is built, and how it differs from the pipeline described in our spec vault.

Everything below was checked against the files on disk in `Netflix_Demo_Project/ALab` and against the composed stage, opened with USD 0.26. Where ALab's own docs say something the files don't show, that is called out.

---

## 1. The short version

- **Same backbone.** Both pipelines give every asset, set and shot one top file that sublayers per-department layers, strongest first. The shot stacks are nearly identical.
- **ALab adds a second library.** Our blocks *hold* the data. ALab's department layers ("domain layers") hold almost nothing: each one references a **fragment**, which is a reusable data bundle in a separate `fragment/` tree. That one extra level is behind most of the other differences.
- **Generic paths inside files.** Every ALab root prim is named `root`, so data always sits at `/root/GEO` and `/root/MATERIAL`. That is what lets any fragment drop onto any entity.
- **Heavier use of composition.** ALab uses every LIVRPS arc, including `inherits` and `specializes`, which we don't use yet. It also payloads every geometry representation separately, and keeps bounds, variants and kinds outside the payloads.
- **Deeper model hierarchy.** Characters and sets are `assembly` kind made of other entities. They also register their own kinds.
- **Previews are built in.** Material purposes (`full` and `preview`), proxy prims, per-entity card textures and display colours let an unloaded or lightweight stage still look right.
- **It is real production data, mess included.** Units disagree between layers, variants generated from templates are empty, some sublayer paths are broken, and the prim types are proprietary. Our specs avoid most of these by design.

---

## 2. Vocabulary map

| Our term | ALab term | Notes |
|---|---|---|
| Entity (asset, set, shot) | **Entity** | The same idea. ALab has one flat `entity/` folder with 363 entities. The type is stored in `assetInfo.entityType` (`prop`, `character`, `environment`, `shot`) rather than in the folder. |
| Assembly file | **Entity file** (`entity/<name>/<name>.usda`) | The top file. It sublayers the department layers. |
| Block | **Domain layer** (`entity/<name>/<domain>/<name>_<domain>.usda`) | One per department or pipeline step: `modelling`, `surfacing`, `rigging`, `layout`, `animation`, `lighting`, … |
| *(none)* | **Fragment** (`fragment/<type>/<domain>/<name>/…`) | The actual data: geo, look, rig, caches, light rigs, assemblies, breakdowns. Domain layers reference fragments. A step-by-step explanation is in `ALab fragments explained.md`. |
| `lodVariant` | **Techvar** (the `geo` variant set) | Technical variants: `render_high`, `display_high`, `deform_high`, `pose`, `base`, … Each one is its own payload file. |
| Set dressing in the set's `dressing` block | **Assembly fragment** | Places entities inside an environment entity. |
| The shot root sublayering the set | **Breakdown fragment** | References the set, the characters, the camera rig and the skydome under `/root`. |
| SVN history | Studio database and the ARK resolver | Published versions are tracked outside the files. An `assetVersionId` attribute is written on the root. |
| `$PROJECT` and relative paths | Relative paths in the release, URIs internally | `ark:/JOB(...)/LIBRARY(entity)/ENTITY(...)/DOMAIN(...)/STATE(delivered)?version=15` |

---

## 3. One prop, end to end: `books_encyclopedias01`

### 3.1 The entity file

`entity/books_encyclopedias01/books_encyclopedias01.usda`

```usda
#usda 1.0
(
    defaultPrim = "root"
    subLayers = [
        @surfacing/books_encyclopedias01_surfacing.usda@,
        @modelling/books_encyclopedias01_modelling.usda@,
        @preview/books_encyclopedias01_preview.usda@
    ]
    upAxis = "Y"
)

def "root" (
    prepend apiSchemas = ["GeomModelAPI"]
    assetInfo = {
        string entityType = "prop"
        string name = "books_encyclopedias01"
    }
    prepend inherits = </__class__/books_encyclopedias01>
    kind = "component"
    prepend specializes = </_root_type>
)
{
    string assetVersionId = "1832460516"
}

class Scope "_root_type" ( doc = "This prim holds the 'fallback' type of the default root prim" )
{
}
```

Compare this with our [Assembly file] spec:

| | Ours | ALab |
|---|---|---|
| Sublayers, strongest first | `lookdev`, `model` | `surfacing`, `modelling`, `preview` |
| Scene data in the top file | None: only the sublayers, metrics, default prim and variant selections | The root prim's kind, `assetInfo`, a version ID, an inherits class, a specializes fallback type and `GeomModelAPI` |
| Root prim | `def Xform "BooksEncyclopedias01"` | `def "root"`, typeless, with its type supplied by `specializes` |
| Stage metrics | Required on every layer | Only `upAxis`. No `metersPerUnit` (see §10) |

Three things here are new to us:

1. **`specializes = </_root_type>`** sets the root's type to `Scope` through the *weakest* arc in LIVRPS. A department can then retype the root from deep inside a reference. Modelling makes it an `Xform` and rigging makes it a `SkelRoot`, and neither has to fight the entity file's own opinion. The class prim is a `class`, so traversals skip it.
2. **`inherits = </__class__/books_encyclopedias01>`** sets up a broadcast point. Any layer above, such as a shot or a set, can write `class "__class__" { over "books_encyclopedias01" { … } }`. That override then reaches *every* copy of the prop, including instanced ones, without touching each instance. ALab uses the same pattern to give one light rig to every instance of the portable TV.
3. **The `preview` layer** carries six card textures (`model:cardTexture{X,Y,Z}{Pos,Neg}`), so the prop can draw as a textured box with `model:drawMode = "cards"`.

### 3.2 A domain layer

`entity/books_encyclopedias01/modelling/books_encyclopedias01_modelling.usda`

```usda
def "root" (
    prepend references = @../../../fragment/geo/modelling/books_encyclopedias01/geo_modelling_books_encyclopedias01.usda@
)
{
}
```

That is the whole file. The domain layer exists only to connect the entity to a fragment. Our `char-robot_model.usdc` would hold the meshes themselves.

ALab's docs say they reference rather than sublayer here for a historical reason: their geometry I/O expected a single root Xform. They also note that sublayering would have worked. They do sublayer where it suits the workflow, for example FX caches on shots (§8).

### 3.3 The geo fragment and its techvars

`fragment/geo/modelling/books_encyclopedias01/geo_modelling_books_encyclopedias01.usda`, abridged:

```usda
def Xform "root" (
    variants = { string geo = "render_high" }
    prepend variantSets = "geo"
)
{
    def Xform "GEO" {}

    variantSet "geo" = {
        "base" {
            float3[] extentsHint = [...]
            over "GEO" ( payload = @base/mesh/geo_modelling_books_encyclopedias01_base_mesh.usd@ ) {}
        }
        "display_high" {
            float3[] extentsHint = [...]
            over "GEO" ( payload = @display_high/mesh/…_display_high_mesh.usd@ ) {}
        }
        "render_high" (
            variants = { string geo_vis = "preview" }
            prepend variantSets = "geo_vis"
        ) {
            float3[] extentsHint = [...]
            over "GEO" ( payload = @render_high/mesh/…_render_high_mesh.usd@ ) {}
            variantSet "geo_vis" = {
                "default" {}
                "preview" {
                    over "GEO" {
                        rel proxyPrim = </root/GEO_PROXY>
                        uniform token purpose = "render"
                    }
                    def Xform "GEO_PROXY" (
                        payload = @display_high/mesh/…_display_high_mesh.usd@
                    ) {
                        uniform token purpose = "proxy"
                    }
                }
            }
        }
        "pose" { … }  "deform_high" { … }  "deform_mid" { … }
        "client_model" {}  "collision" {}  "muscles" {}  "scan_low" {}  …   # empty
    }
}
```

On disk:

```
fragment/geo/modelling/books_encyclopedias01/
├── geo_modelling_books_encyclopedias01.usda      the fragment: variants, extents, payload arcs
├── base/mesh/…_base_mesh.usd
├── render_high/mesh/…_render_high_mesh.usd
├── display_high/mesh/…_display_high_mesh.usd     generated in Houdini from render_high
├── deform_high/mesh/…
├── deform_mid/mesh/…
└── pose/mesh/…_pose_mesh.usd                      sublayers render_high, overrides points only
```

What to learn from this:

- **One payload per representation.** Each techvar is a separate file, because each is made at a different time by a different process. For example, `display_high` is generated automatically once `render_high` is published. Picking a variant loads only that file.
- **Light facts sit outside the payload.** The variant sets, `extentsHint` and kind are all in the small `.usda`. Open the stage with nothing loaded and you still get the correct bounding boxes, every variant choice and the full model hierarchy. That is what allows frustum culling and fast scene scrubbing.
- **Proxies come from a variant, not from fixed scopes.** `GEO` and `GEO_PROXY` are siblings under `root`, linked by `proxyPrim`, and the `geo_vis` variant turns that pairing on or off per entity. Our [Asset scene graph] uses fixed `Geo/Render` and `Geo/Proxy` scopes, which is simpler but can't be turned off per placement.
- **`pose` is a points-only override.** It sublayers `render_high` and overrides only `points`, so the posed version keeps the UVs, `pref` and display colours. It is a cheap way to show a non-bind pose before rigging is done.
- **Templates leave empty variants behind.** About half the `geo` variants are empty (`muscles`, `maquette`, `scan_*`, …) because the files are generated from a template. ALab's own docs flag this as something they want to clean up.

### 3.4 The look fragment

```
fragment/look/surfacing/books_encyclopedias01/
├── look_surfacing_books_encyclopedias01.usda          payloads the binding layer
└── render_high/
    ├── binding/look_surfacing_books_encyclopedias01_render_high_binding/render_high.usda
    └── texture/look_surfacing_books_encyclopedias01_render_high_texture/
        ├── books_encyclopedias01_surfaceColor.<UDIM>.exr
        ├── books_encyclopedias01_roughness.<UDIM>.exr
        ├── books_encyclopedias01_metallic.<UDIM>.exr
        ├── books_encyclopedias01_ior.<UDIM>.exr
        ├── books_encyclopedias01_ntu.<UDIM>.exr              normal
        ├── books_encyclopedias01_ao.<UDIM>.exr
        ├── books_encyclopedias01_role_preview_texture.jpg
        └── books_encyclopedias01_proxy_role_preview_texture.jpg
```

The binding layer, abridged:

```usda
over "root" {
    def Scope "MATERIAL" {
        def Material "usd_preview_proxy" { … 512px jpg … }
        def Material "usd_preview"       { … 1k jpg … }
        def Material "usd_full"          { … UDIM EXRs … }
    }
    over "GEO" {
        rel material:binding:full    = </root/MATERIAL/usd_full>
        rel material:binding:preview = </root/MATERIAL/usd_preview>
    }
    over "GEO_PROXY" {
        rel material:binding:preview = </root/MATERIAL/usd_preview_proxy>
    }
}
```

The binding layer binds onto `/root/GEO`. It can do that blind, because every geo fragment puts its meshes at `/root/GEO`. Our `lookdev` block would bind onto `/CharRobot/Geo/…`, a path that holds only for that one asset. Materials and textures are covered in §7.

---

## 4. Characters and sets: entities made of entities

### 4.1 A character

`entity/stoat01/stoat01.usda` sublayers `rigging` and `assembly`, and its root has kind **`assembly`**. The assembly fragment builds the character out of three more entities:

```usda
def Xform "root" ( kind = "assembly" )
{
    def Xform "body_M_hrc"     ( prepend references = @…/entity/stoat_body01/stoat_body01.usda@ ) {}
    def Xform "outfit_M_hrc"   ( prepend references = @…/entity/stoat_outfit01/stoat_outfit01.usda@ ) {}
    def Xform "backpack_M_hrc" ( prepend references = @…/entity/stoat_backpack01/stoat_backpack01.usda@ ) {}
}
```

Composed, it looks like this:

```
stoat              Xform  assembly   vsets: hasanimfx, geo, geocache, skeleton, alfro, geo_vis
  body_M_hrc       Xform  component  vsets: alfro, geo, geo_vis
  outfit_M_hrc     Xform  component  vsets: geo, weave, geo_vis
  backpack_M_hrc   Xform  component  vsets: geo, geo_vis
```

Our [Asset scene graph] says every asset root is a `component` and nothing below it is a model. So a character can't be made of separately addressable models in our pipeline, while in ALab the body, outfit and backpack are each their own entity, surfaced and published on their own. This matters for the open question in our spec about where `/Rig` sits relative to `/Geo`.

### 4.2 A set

`alab_set01` (kind `assembly`) nests three levels of models:

```
alab_set01                          Xform  assembly
  lab_workbench01_0001              Xform  assembly        a sub-assembly entity, itself placed
    shelf01                         Xform  group
      chemistry_test_tube03_0022    Xform  component  instanceable
    workbench01                     Xform  group
  lab_structure01_0001              Xform  assembly
    structure_base01_0001           Xform  component  vsets: geo, geo_vis, spawn
    wall01                          Xform  group
```

Compare with our [World scene graph]:

| | Ours | ALab |
|---|---|---|
| Top | `/World` (assembly) with fixed scopes: `Characters`, `Props`, `Environment`, `FX`, `Cameras`, `Lighting` | `/root` (assembly). Children are whatever the breakdown places |
| Grouping | One level of `group` scopes, then instances | Assemblies inside assemblies, with `group` Xforms for spatial grouping (`shelf01`) |
| Instance names | `CrateA`, `CrateB` (letters) | `chemistry_test_tube03_0022` (entity name plus a four-digit counter) |
| Lights | Under `/World/Lighting` | `/root/lightrig01`, plus asset light rigs nested inside props |
| Render settings | `/Render` | Not in the release. Lighting overrides arrive through a `lightingrenderovers` domain |

Our fixed scopes are easier to navigate and to write tools for. ALab's open structure lets a set be built from pre-dressed sub-sets (`lab_workbench01`), which is our open question: "Can instances be grouped inside a scope, such as `/World/Props/Kitchen/Kettle`?" ALab's answer is yes. Its grouping prims are `Xform` with kind `group`, which matches what our spec proposes.

### 4.3 Kinds

The composed stage contains these kinds:

```
component 1877   group 60   assembly 13   model 5
lightrig 9   lights 9   cameras 2   geometry 2   volumes 2   portals 2   blockers 2   beamFilters 2   distantFilters 2
```

- The custom kinds (`lightrig`, `lights`, …) come from ALab's own `pluginInfo.json`, which isn't in the release, so USD warns about them. Their docs show the registration: `setpiece`, `part`, `camera` and `lightrig` derive from `component`, while `shot`, `environment` and `character_asmb` derive from `assembly`.
- The five audio prims are authored as kind `model`. Our [Kind] note says `model` is abstract and never authored, and USD's guidance agrees, so this is one of ALab's quirks.
- The model hierarchy is unbroken from `/root` down to every component: `assembly`, then `assembly`, then `group`, then `component`. That follows the grammar our [Kind] note describes.

---

## 5. The shot: `mk020_0281`

### 5.1 The layer stacks side by side

```
Ours (shot root kilo-0010.usda)         ALab (entity/mk020_0281/mk020_0281_light_pre_input.usda)
strongest first                          strongest first
─────────────────────────────            ─────────────────────────────────────────────
lighting                                 lighting       sublayers lightingrenderovers; refs the lightrig fragment
fx                                       fx
                                         crowd
                                         charfxcache    sublayers fxcache fragments directly
anim                                     animation      sublayers animfxcache, animbase (subdomains)
layout                                   layout         refs assembly/layout, cameracache, geocache fragments
<set assembly>                           assembly       refs the breakdown fragment (set + characters + camera)
                                         edit           refs the shotrange fragment (frame range) and audio fragments
```

`entry.usda` then sublayers three things: `baked_procedurals`, `trailer_cameras` and that shot file. It also sets the stage metrics and the frame range, 1004–1057.

### 5.2 What differs

- **How the set arrives.** Our shot root sublayers the set assembly directly. ALab's `assembly` domain references a **breakdown fragment**, which places every entity in the shot by reference under `/root`, including `alab_set01`, `stoat`, `remi`, `camera01` and the skydome. So the set is one placed entity among others, not a layer.
- **Who owns the frame range.** In our spec the `layout` block authors it. In ALab an `edit` domain at the *bottom* of the stack owns it, as a typed `ALEditFrameRange` prim with a `range` variant set (`tight`, …). It is the weakest opinion, so any department above can override it.
- **Subdomains.** `animation` sublayers `animbase` and `animfxcache`. That lets animation iterate internally and deliver a single domain downstream. We have one block per concern and no nesting.
- **Departments we don't have yet:** `crowd`, `charfxcache`, `edit`, `lightingrenderovers`. These fill the gaps our [Assembly file] lists as open (rig and fx placement).

### 5.3 Cameras use a domain variant

Cameras offer a `camera_domain` variant (layout or animation) instead of letting the two departments' opinions layer on top of each other. You see *one* department's camera, never a blend of both. That deliberately goes against USD's usual "stronger layer wins per attribute" behaviour, because a half-overridden camera is worse than either whole one.

---

## 6. Variants and fallbacks

| | Ours ([VariantSet names]) | ALab |
|---|---|---|
| Standard sets | `lodVariant` (`LOD0`…), `damageVariant` | `geo`, `geo_vis`, `geocache`, `skeleton`, `camera_domain`, `alfro`, `weave`, `spruce`, `spawn`, `standin`, `simrig`, … |
| Default selection | **Authored** in the asset's assembly | **Never published** on entities. Resolved at load time by *variant fallbacks* |
| Who picks | Layout or lighting, in their own block | Consumers, through fallbacks set per studio, show, department or shot, or by explicit selection |
| Naming style | camelCase set names, PascalCase or lowercase values | snake_case set and variant names |

Variant fallbacks are a USD feature we don't use. You register them in a `pluginInfo.json` (`UsdVariantFallbacks`) or set them in code before opening a stage (`Usd.Stage.SetGlobalVariantFallbacks`). An excerpt from ALab's docs:

```json
"UsdVariantFallbacks": {
    "geo":      ["render_high", "display_high"],
    "geocache": ["animfinal_render_high", "animbase_render_high"],
    "alfro":    ["render"],
    "weave":    ["render"]
}
```

A list means "use the first one that exists". So an animator's environment can prefer `display_high` while the render farm prefers `render_high`, and both work from the same published files without anyone authoring a selection.

The release doesn't ship the fallback plugin, so `Usd.Stage.GetGlobalVariantFallbacks()` returns nothing here. Some ALab fragments therefore author a selection after all, for example `geo = "render_high"` in the geo fragment, so the files work without the plugin.

---

## 7. Materials and textures

| | Ours ([Texture filenames], [Texture export]) | ALab |
|---|---|---|
| Channel layout | Packed `aormt` (AO, roughness, metalness in RGB). `bc`, `n`, `e`, `op`, `m`, `disp` | One map per channel: `surfaceColor`, `roughness`, `metallic`, `ior`, `ntu` (normal), `ao` |
| Channel tokens | Short and closed (`bc`, `n`) | Descriptive camelCase |
| Resolution in filename | Yes (`_4k`) | No. Resolution depends on which package you install (1k techvar or 4k texture pack), under the same filenames |
| UDIM | `.1001.exr` | `.<UDIM>.exr` in the material, tiles `1001`… on disk |
| File format | Scanline ZIP EXR, no mip-maps, plus a `.rat` per EXR | Tiled, mip-mapped half-float EXR in ACEScg. Previews are sRGB JPEG |
| Renderer reach | `.rat` works only in Houdini and Karma | Any renderer that reads tiled EXR (Glimpse, Karma, RenderMan, Arnold) |
| Preview shading | Not specified | `material:binding:preview` to `UsdPreviewSurface` with 1k JPEGs. Proxy geometry gets a 512px JPEG |
| Final shading | One binding | `material:binding:full` |
| Where materials live | `/CharRobot/Mtl` | `/root/MATERIAL` |

What to learn:

- **Material purposes** (`full` and `preview`) let the viewport use cheap preview materials while the renderer uses full ones, all from one published look and with no switching. This is standard USD (`UsdShadeMaterialBindingAPI` with a purpose token).
- **Separate channel maps** mean more files, but any department or DCC can read a channel without knowing a packing rule. Packing (`aormt`) is a renderer-efficiency choice, while separate maps favour hand-off between departments.
- **The texture pack swap.** The 4k pack overwrites 1k textures with the same names, so resolution is a deployment choice rather than an authoring one. Our `_<resolution>` token makes resolution part of each texture's identity instead.
- **The `.rat` question.** ALab ships mip-mapped EXRs, which Karma can read without converting to `.rat`. That is relevant to our open note in [Texture export] about whether Karma converts again.

---

## 8. Animation and caches

- **Geocache.** Animated geometry is a fragment (`fragment/geocache/<animbase|layout>/<character>/render_high/cache/…/payload.usdc`). It is exposed through a `geocache` variant (`animbase_render_high`, `layout_render_high`) that payloads it under `geo = render_high`. Any department's animation can be swapped in as a variant.
- **Skeleton caches.** When a character has a UsdSkel skeleton, a skeleton-only cache is written alongside. Crowds reuse it as clip data.
- **FX caches are sublayered, not referenced.** A sublayered FX fragment can override *any* prim in the shot, and it is guaranteed to sit above the animation layers. That is the same reasoning as our `fx` block sitting above `anim`.
- **Value clips.** Simulation caches are chunked per frame (`payload/animated_data.1004.usdc` …) and stitched with `clip.usda`, `clip.manifest.usda` and `clip.topology.usdc`. The bonsai's "keep alive" loop uses a value clip to retime 100 frames over 5000. We have no spec for chunked caches. Our [Project tree] only reserves `cache/`.
- **Procedurals.** Fur (Alfro) and cloth (Weave) are Glimpse render procedurals that only work inside NAS. The `baked_procedurals` package replaces them with `BasisCurves`, sublayered in `entry.usda`. That is a neat example of using one sublayer to swap in a portable version of proprietary data.

---

## 9. Instancing

| | Ours ([Instancing]) | ALab |
|---|---|---|
| Where `instanceable` goes | On the referencing prim, set by dressing or layout | The same: on the placed entity root |
| Default | 5–200 repeats become instanceable references | Every entity in an environment is instanced by default |
| Overrides | Transform, visibility and material on the instance root | The same, plus class inherits to reach inside all instances at once |
| PointInstancer | SOPs, then a SOP Import LOP | Native `PointInstancer`, with nested instancing for vegetation (`spruce`, `spawn` variant sets) |
| Scale here | — | 1,431 instanceable prims sharing 387 prototypes |

These match our spec closely. The one technique to note is **class inherits on instances**: an override authored on `/__class__/<entity>` reaches every instance without deinstancing.

---

## 10. Stage metrics, paths and versions

| | Ours ([Stage metrics], [File paths]) | ALab |
|---|---|---|
| Units | `metersPerUnit = 1`, required on every layer | The stage is in **centimetres** (`0.01`, set on `entry.usda`). The books are about 22 units tall |
| Consistency | Every published layer states the metrics | Inconsistent. The look fragment states `metersPerUnit = 1`, most entity and geo layers state nothing, and `entry.usda` states `0.01` |
| Up axis | `Y` | `Y` |
| Frame rate | Project rate on every layer | 24 fps where stated |
| Paths | Relative inside published USD. `$PROJECT` only in HIP files | Relative in the release. Internally they use ARK URIs resolved by a custom resolver, which can switch `STATE(delivered)` to `STATE(latest)` per process |
| Versions | SVN. No versions in filenames | No versions in the shipped filenames, an `assetVersionId` on roots, and history in their database |

**The unit mismatch is the lesson.** USD gives no error when layers disagree on `metersPerUnit`. Bring ALab's look fragment into a stage on its own and it claims metres, while the geometry is in centimetres. This is exactly the silent failure our [Stage metrics] spec warns about. ALab works only because everyone opens it through `entry.usda`.

ALab's docs also note that without their resolver they would set `PXR_AR_DEFAULT_SEARCH_PATH` to `entity/` and `fragment/`. Then paths could be written as `@entity/books_encyclopedias01/…@` instead of `../../../`. That is a middle ground between our relative paths and a full resolver.

---

## 11. Naming

| | Ours | ALab |
|---|---|---|
| Entity names | `<category>-<name>`, hyphenated: `prop-books-encyclopedias` | snake_case with a number: `books_encyclopedias01` |
| Published files | `<name>_<block>.<ext>` | `<fragtype>_<domain>_<name>_<techvar>_<assettype>.<ext>` |
| Separator rule | `_` between tokens, `-` inside a token | `_` everywhere |
| Prims | PascalCase, named after the asset | snake_case and generic: `root`, `GEO`, `MATERIAL`, with suffix conventions such as `_M_hrc` (middle, hierarchy) and `_geo` |
| Instances | Letters: `CrateA` | Counter: `_0001` |

The trade-off:

- **ALab's filenames can't be parsed by machine.** In `geo_modelling_books_encyclopedias01_render_high_mesh.usd` you can't tell where the entity name ends without a lookup table, because `books_encyclopedias01` and `render_high` both contain underscores. Our hyphen-inside-a-token rule makes every filename split cleanly.
- **ALab's prim names are generic on purpose.** `/root/GEO` is the same in every asset, so any look, rig or cache can address it without knowing which asset it is on. Our `/CharRobot/Geo` is easier to read in a scene tree but is tied to one asset.

---

## 12. Where ALab is weaker

| Issue | What we saw | Our spec that avoids it |
|---|---|---|
| Inconsistent units | The look fragment says metres and the stage says centimetres | [Stage metrics]: every layer states them |
| Broken sublayer paths | All 333 `pose` meshes sublayer `…_render_high_mesh.usdc`, but the shipped file is `.usd`. The pose variant loses its base data | [Published USD filenames]: "Changing a file's extension counts as renaming it" |
| Empty variants from templates | About 15 empty `geo` variants per asset | Our "light specs" rule: author only what is needed |
| Proprietary types | `ALEditFrameRange`, `ALAudio`, and kinds that aren't registered, so loading prints warnings | [Schemas]: only the schemas that ship with USD and Houdini |
| Filenames that can't be parsed | Underscores both inside names and between tokens | [Filename grammar] |
| Abstract kind authored | `kind = "model"` on the audio prims | [Kind] |
| Missing textures | `stoat_outfit01` and `tool_wrench_boxend03_roughness` UDIMs aren't in either texture pack | — |
| Selection authored despite the "never publish selections" rule | `geo = "render_high"` written in geo fragments | — |

ALab is upfront about this. Its README says it "exhibits the complexities (and some of the messiness) of real production assets."

---

## 13. Ideas worth considering for our pipeline

These are ordered roughly by value against cost, and each names the spec it would touch. They are notes for learning, not decisions.

1. **Keep light facts outside payloads** (extents, variant sets, kind), and author `extentsHint` at publish. Then an unloaded stage shows bounds and choices. *Touches [Asset scene graph], [Assembly file].*
2. **Add material purpose bindings**: a `preview` `UsdPreviewSurface` beside the full material. That gives cheap, consistent viewport looks. *Touches [Asset scene graph] (`Mtl`), [Texture export].*
3. **Use variant fallbacks instead of authored defaults** for representations (`lodVariant`). Departments get the representation they want from one published file. *Touches [VariantSet names].*
4. **Give every asset a `/__class__/<asset>` inherits arc**, so shots and sets can broadcast an override to every instance of an asset. It costs one line per assembly file. *Touches [Assembly file], [Instancing].*
5. **Use one payload per representation** (`LOD0`, `LOD1`, proxy), so switching loads only what's needed. *Touches [Published USD filenames].*
6. **Consider a fallback type through `specializes`** if a rig block ever needs to turn the asset root into a `SkelRoot`. *Touches the open UsdSkel question in [Asset scene graph].*
7. **Put the frame range in the weakest shot layer** (an edit or range block at the bottom), not in layout. *Touches [Stage metrics], [Assembly file].*
8. **Use value clips for chunked caches** when sims get large. *Touches [Project tree] (`cache/`).*
9. **Decide whether characters can be assemblies of components.** ALab shows the pattern. Our current rule rules it out. *Touches [Asset scene graph], [Kind].*
10. **Hold off on the fragment library.** It earns its cost when data is shared between assets (look variations, shared rigs). Until we need that, our blocks-hold-data design has one less level of indirection to debug.

---

## 14. Exploring it yourself

All paths are relative to `Netflix_Demo_Project/ALab`.

```bash
# The whole shot (frames 1004–1057); in Houdini, a Sublayer LOP on entry.usda
usdview entry.usda

# One prop: entity, then domain layer, then fragment
usdview entity/books_encyclopedias01/books_encyclopedias01.usda
usdview fragment/geo/modelling/books_encyclopedias01/geo_modelling_books_encyclopedias01.usda

# A character built from three entities
usdview entity/stoat01/stoat01.usda

# Set dressing, with instancing
usdview fragment/assembly/assembly/alab_set01/assembly_assembly_alab_set01.usda

# Point instancer with nested instancing
usdview fragment/spruce/modelling/vegetation_bonsai01/spruce_modelling_vegetation_bonsai01.usda

# Value-clip sim cache
usdview fragment/fxcache/charfxcache/stoat_alfro/base/cache/mk020_0281_fxcache_charfxcache_stoat_alfro_base_cache/clip.usda
```

Python one-liners (the system Python has `pxr`):

```python
from pxr import Usd, UsdUtils
stage = Usd.Stage.Open("entry.usda", Usd.Stage.LoadNone)   # bounds and variants only, no meshes
prim = stage.GetPrimAtPath("/root/stoat")
prim.GetVariantSets().GetNames()                            # every representation it offers
prim.GetPrimStack()                                         # every layer that has an opinion on it
UsdUtils.ComputeAllDependencies("entry.usda")               # (layers, assets, unresolved)
```

Things to try in Houdini:
- Set the viewport to **Proxy** and then **Render** purpose on `/root/alab_set01` and watch `geo_vis` take effect.
- Switch `/root/camera01` between `camera_domain` variants.
- Set `/root/alab_set01` to draw mode `cards` to see the preview layers.

---

*Spec names in [brackets] are notes in our vault (`USD_Pipeline/Specs` and `Concepts`).*
