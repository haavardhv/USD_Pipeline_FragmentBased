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
geo         reference   asset /Root                                     /Root Scope, empty    payloads onto Geo, Geo/Render, Geo/Proxy
binding     reference   asset /Root                                     /Root, def or over    lookVariant, each look referenced onto /Root
mtl         reference   a slot /Root/Mtl/<Slot>, by a binding           /Root Material
nodegraph   reference   inside a material, by an mtl                    one NodeGraph
placement   reference   set /World/Environment/<Name>                   /Root Xform, empty
                        shot /World/Props/<Name>
scatter     reference   as placement                                    /Root Scope, empty,   payloads onto Instances, Instances/Render,
                                                                        one PointInstancer    Instances/Proxy
lightrig    reference   set or shot /World/Lighting/<Name>              /Root Xform, empty    lightVariant, each rig referenced onto /Root
camera      reference   shot /World/Cameras/<Name>                      /Root Camera
edit        sublayer    set or shot, at absolute paths, over its base   overs only
```

## Notes

- A type exists only if a tool needs to tell it apart. The list is closed, and only a change to this spec extends it. `rig` and `cache` are reserved and not used yet.
- `fragment_types.json` is this table as data, for the tools. It sits at the top of the project tree, and a change goes here first.
- A fragment carries no identity: no `kind` and no `assetInfo`. Those belong to the entity.
- Every data file has one root prim, `/Root`, which is its default prim, with the data below. "Empty" means the root carries no properties and no metadata. An edit has no root: it is written where the prims it changes live.
- Referenced types are authored under `/Root` in Houdini. To work in context, reference that branch onto where it lands.
- A fragment with several files has a front door, `<name>_<type>.usda`, written by the fragment assembler in the [[Workbench]]. It holds the variant set, the arc to each file, the purposes and `extentsHint`, so an unloaded geo or scatter still has its bounds. A fragment with one file is its own data and has no front door.
- Geo and scatter files are payloads, so they can stay unloaded. Looks and light rigs are references, so they are there when the geometry is not.
- A binding fills each of its slots with a reference to an mtl fragment. It binds only slots it fills and fills only slots it binds. The asset lists its geo and its binding, never its materials.
- A placement writes the full transform of every prim it places: the ops and `xformOpOrder`. An asset root carries no transform.
- An edit is written against a base, the entity it edits. Every over must land on a prim the base has, and not inside an instance unless the edit also sets `instanceable = false` on that instance. A prune is an edit that only deactivates or hides.
- A light rig's lights can't link to prims outside the rig, because a reference can't reach outside the prim it lands on. The pipeline doesn't use light linking.
- [[mz_fragment_rop]] writes one data file per publish and checks it against its type. It never reshapes the data. [[mz_fragment_export]] writes geo from Blender and does reshape, because Blender can't author this shape itself.
- Every fragment file records `fragment_type`, `fragment_arc` and where it came from in `customLayerData`. Variant files also record `variant_set`, `variant` and `purpose`, and an edit records `fragment_base`.

## Open

- Where does `/World/Characters` content come from: a `cache` fragment, a placement, or both?
- Who publishes `/World/FX`, and as which type?
- Does `fragment_types.json` live once per project tree, or once for the pipeline, copied into each?
