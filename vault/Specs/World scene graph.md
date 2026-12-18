---
type: spec
status: draft
summary: The prim hierarchy under /World that every set and shot authors into.
---

# World scene graph

The prim hierarchy of a composed set or shot. What an asset looks like inside is in [[Asset scene graph]]. How prims are named is in [[Prim names]]. What types and kinds mean is in [[Schemas]] and [[Kind]].

## Structure

```
prim                 type             kind        from
/World               Xform            assembly    the entity
  /Characters        Scope            group
    /<Instance>      Xform            component
  /Props             Scope            group
    /<Layer>         Xform            group       the entity; a placement or scatter lands here, in a shot
  /Environment       Scope            group
    /<Layer>         Xform            group       the entity; a placement or scatter lands here, in a set
      /<Instance>    Xform            component   placed by the placement
  /FX                Scope
  /Cameras           Scope
    /Main            Camera                       the shot's camera fragment
  /Lighting          Scope            group
    /<Rig>           Xform            group       the entity; a light rig lands here
      /<Light>       UsdLux light
/Render              Scope                        render fragments
  /<Name>            RenderSettings               a render fragment: Animatic, Final
    /<Product>       RenderProduct                Beauty
      /<Var>         RenderVar                    Color, Albedo
```

## Notes

- Sets and shots author into the same structure. The entity file holds the scopes and the landing prims, with their types and kinds. Fragments bring everything below. A camera is the exception: its fragment's root is the Camera, so it brings the landing prim's type.
- A layer, a rig or a render settings prim is named after its fragment, as in [[Fragment names]]. A shot has exactly one camera, always `Main`, so render settings and husk can name it without knowing the shot.
- An instance's type and kind come from the asset's root through the reference. Whoever places the asset authors neither.
- A scope is a `group` only if it holds models. `Lighting` holds rigs, which are groups. `FX` and `Cameras` hold no models, so they have no kind.
- Inside a layer, a placement may group instances under an `Xform` or `Scope` of kind `group`, such as `Fences`, and may hold small PointInstancers. Large ones are scatter fragments, as in [[Instancing]].
- Lights are any UsdLux type, such as `DomeLight` or `RectLight`. A rig's lights reach only prims inside the rig, so there is no light linking.
- `/Render` holds the render settings. It is outside the model hierarchy and has no kind.
- A settings prim's products and vars sit below it, so each render fragment authors one subtree and several sit side by side. husk finds a settings prim by its name under `/Render`.
- An asset is referenced at `<Layer>/<Instance>` or `/World/Characters/<Instance>`: `Hero`, `CrateA`, `CrateB`. Repeats take letters, not numbers.

## Open

- Who establishes `/World/FX`?
- Where do vehicles go?
- Do FX publishes ever arrive as referenced components? If so, `/World/FX` becomes a `group`.
