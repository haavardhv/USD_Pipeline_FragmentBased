---
type: spec
status: draft
summary: How repeated assets are instanced in a set or shot, and which fragment carries them.
---

# Instancing

How repeated assets are instanced in a set or shot. Where placed assets sit is in [[World scene graph]], and the fragment types are in [[Fragments]].

## Structure

```
plain reference          a handful of hand-placed assets                          placement
instanceable reference   5 to 200 repeats that vary only at the instance root     placement
PointInstancer           small, hand-built                                        placement
                         hundreds or more, procedural: foliage, rocks, crowds     scatter
```

## Notes

- `instanceable` is authored on the prim that carries the reference, by the placement that places the asset. An asset never sets it on itself.
- An instance can vary its transform, visibility and material binding on its root prim. Prims inside an instance can't be overridden, and an edit that tries is refused unless it also sets `instanceable = false` on the instance.
- Each distinct variant selection makes its own prototype, so the instances of one asset share a handful of selections at most.
- A scatter fragment holds one PointInstancer in binary payload files, one per purpose, so a forest stays a few files and can be left unloaded. Its proxy can carry fewer points. The instancer sits right under the layer the scatter lands on, and it and its `Prototypes` are `group`s, so the prototypes stay models.
- A PointInstancer's prototypes live under it, in `Prototypes`, and each references an asset entity with its variant selection.
- mtl fragments are referenced instanceable into their slots, so one material is one prototype however many assets wear it.

## Open

- Where is the line between instanceable references and a PointInstancer, between 200 and a few hundred?
- How are instancer prims and their prototypes named? Houdini writes `EnvPebbles_model_A`, which breaks [[Prim names]].
- Built in SOPs with Copy to Points and a SOP Import LOP, or in LOPs with [[mz_pointinstancer]]?
