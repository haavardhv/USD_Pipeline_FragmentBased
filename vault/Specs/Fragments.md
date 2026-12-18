---
type: spec
status: draft
summary: The closed list of fragment types, how each enters a stage, where it lands, and what its data file looks like.
---

# Fragments

All published data lives in fragments. An [[Entity file]] only lists them. Where they live is in [[Project tree]], and what their files are called is in [[Published USD filenames]].

## Structure

```
type        arc         lands on                                        data file root        variant files
geo         reference   asset /Root                                     /Root untyped, empty  payloads onto Geo, Geo/Render, Geo/Proxy
binding     reference   asset /Root                                     /Root untyped,        lookVariant, each look referenced onto /Root
                                                                        def or over
mtl         reference   a slot /Root/Mtl/<Slot>, by a binding           /Root Material
nodegraph   reference   inside a material, by an mtl                    one NodeGraph
placement   reference   set /World/Environment/<Name>                   /Root untyped, empty
                        shot /World/Props/<Name>
scatter     reference   as placement                                    /Root untyped, empty, payloads onto /Root, or Render and Proxy
                                                                        one PointInstancer    (Scopes of kind group)
lightrig    reference   set or shot /World/Lighting/<Name>              /Root untyped, empty  lightVariant, each rig referenced onto /Root
camera      reference   shot /World/Cameras/<Name>                      /Root Camera
render      sublayer    set or shot, under /Render                      no root: /Render/<Name>
                                                                        RenderSettings
edit        sublayer    set or shot, at absolute paths, over its base   overs only
```

## Notes

- A type exists only if a tool needs to tell it apart. The list is closed, and only a change to this spec extends it. `rig` and `cache` are reserved and not used yet.
- `fragment_types.json` is this table as data, for the tools. It sits at the top of the project tree, and a change goes here first.
- A fragment carries no identity: no `kind` and no `assetInfo`. Those belong to the entity.
- Every data file has one root prim, `/Root`, which is its default prim, with the data below. "Empty" means the root carries no properties and no metadata.
- A root that only holds other prims is a container and has no type: geo, scatter, placement, light rig and binding. Front doors have an untyped root too. The prim a fragment lands on is typed by the front door or the [[Entity file]]. A root that is itself the data keeps its type: the Material of an mtl, the NodeGraph of a nodegraph, the Camera of a camera.
- A root is authored untyped from the start, because a later opinion can't take a type away.
- A scatter's instancer sits right under the prim the entity lands it on: one file payloads onto `/Root` itself. With purposes, `Render` and `Proxy` are Scopes of kind `group`, so the model hierarchy runs unbroken to the prototypes. An edit has no root: it is written where the prims it changes live. Nor has a render: it authors only under `/Render`.
- Referenced types are authored under `/Root` in Houdini. To work in context, reference that branch onto where it lands.
- A fragment with several files has a front door, `<name>_<type>.usda`, written by the fragment assembler in the [[Workbench]]. It holds the variant set, the arc to each file, the purposes and `extentsHint`, so an unloaded geo or scatter still has its bounds. A fragment with one file is its own data and has no front door.
- Geo and scatter files are payloads, so they can stay unloaded. Looks and light rigs are references, so they are there when the geometry is not.
- A binding fills each of its slots with a reference to an mtl fragment. It binds only slots it fills and fills only slots it binds. The asset lists its geo and its binding, never its materials.
- A placement writes the full transform of every prim it places: the ops and `xformOpOrder`. An asset root carries no transform.
- An edit is written against a base, the entity it edits. Every over must land on a prim the base has, and not inside an instance unless the edit also sets `instanceable = false` on that instance. A prune is an edit that only deactivates or hides.
- A render fragment is one way to render, such as `render-animatic` or `render-final`. It is sublayered rather than referenced, so its settings can name a camera under `/World/Cameras`. Its prims are in [[World scene graph]], its values in [[Render settings]].
- A light rig's lights can't link to prims outside the rig, because a reference can't reach outside the prim it lands on. The pipeline doesn't use light linking.
- [[mz_fragment_rop]] writes one data file per publish and checks it against its type. It never reshapes the data. [[mz_fragment_export]] writes geo from Blender and does reshape, because Blender can't author this shape itself.
- Every fragment file records `fragment_type`, `fragment_arc` and where it came from in `customLayerData`. Variant files also record `variant_set`, `variant` and `purpose`, and an edit records `fragment_base`.

## Open

- Where does `/World/Characters` content come from: a `cache` fragment, a placement, or both?
- Who publishes `/World/FX`, and as which type?
- Is a render fragment shared by every shot, with the camera picked at render time (husk `--camera`), or one per shot that names its camera?
- Does `fragment_types.json` live once per project tree, or once for the pipeline, copied into each?
