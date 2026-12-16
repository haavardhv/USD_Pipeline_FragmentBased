---
type: spec
status: draft
summary: The prim hierarchy inside every published asset, and which fragment brings each part.
---

# Asset scene graph

The prim hierarchy of a composed asset. Where the asset is placed in a scene is in [[World scene graph]]. How prims are named is in [[Prim names]]. What types and kinds mean is in [[Schemas]] and [[Kind]].

## Structure

```
prim              type                 kind              from
/Root             Xform                component         the entity: type, kind, assetInfo
                                                         geo front door: variants, extentsHint
  /Geo            Scope                                  geo front door
    /Render       Scope                                  geo front door, payload per variant
      /<Part>     Xform                (subcomponent)    geo data file
        /<Mesh>   Mesh                                   geo data file
    /Proxy        Scope                                  geo front door, payload per variant
      /<Part>     Xform                                  geo data file
        /<Mesh>   Mesh                                   geo data file
  /Mtl            Scope                                  binding
    /<Slot>       Material                               an mtl fragment, referenced by the binding, instanced
  /Rig            SkelRoot                               rig, not used yet
    /Skel         Skeleton
```

## Notes

- The root prim is the default prim, and is always named `Root`. Its `assetInfo` carries the asset's name, such as `char-robot`. The [[Entity file]] authors it, with its type and kind. The geo and binding fragments land on it with untyped roots.
- Geometry sits behind payloads. Everything else stays above them, so an unloaded asset still has its kind, variants, purposes, materials and an `extentsHint` on `Root`.
- Each variant of the geo variant set payloads its own file onto `Render` and `Proxy`. Without purposes, the payload goes on `Geo`.
- A geo data file is `/Root`, untyped and carrying nothing, with the parts and meshes below. The payload maps it onto the prim that holds the arc, so its root name never reaches the stage.
- Every asset root is a `component`, whatever its category. The root is the only model in an asset: nothing below it is a `component`, `group` or `assembly`.
- The root carries no transform. Whoever places the asset writes the full transform.
- `Render` and `Proxy` exist only in assets with purposes. Each authors its purpose, `render` or `proxy`, and its children inherit it.
- `Proxy` has its own parts. It does not mirror the parts in `Render`.
- Without purposes, parts and meshes sit directly under `Geo`.
- Parts are optional, nest to any depth and are `Xform`, never `Scope`. A mesh can also sit directly under `Geo`, `Render` or `Proxy`.
- `subcomponent` is optional. It goes only on a part someone needs to pick or address on its own, such as a door or a wheel.
- A material slot is a named `Material` prim under `Mtl`, such as `Stone`. Meshes, or the GeomSubsets of a mesh with several slots, bind to the slot, and the binding fills it with an mtl fragment. One look covers every geo variant: a binding on a part a variant doesn't have does nothing.
- A binding on `Geo` reaches both `Render` and `Proxy`. Viewport and render quality are render contexts inside one material.
- Placed in a scene, the root takes the instance's name and everything below it keeps its path: `/World/Characters/Hero/Geo/Render/Head`.

## Open

- UsdSkel may need the meshes below the SkelRoot, and here `/Rig` sits beside `/Geo`. Test before any asset uses UsdSkel.
