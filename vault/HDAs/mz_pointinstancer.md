---
type: hda
status: draft
hda: Havard::Lop/mz_pointinstancer::1.0
summary: The LOP that builds a PointInstancer from SOP points and prototype prims.
---

# mz_pointinstancer

Scatters the prims on its input over the points of a SOP.

## Structure

```
input 1            Prototypes: the stage holding the prototype prims

primitive_name     default RockScatter
Import SOP Points  soppath (default ../null1)      pointsopgroup
Prototypes         protopattern (default %kind:component)
                   newprotoindexsrc   none | random | intattr | strattr
                   newseed | newintattr (protoindex) | newstrattr (protoname)
                   makeinstanceable

result             /<primitive_name>                      Xform, kind group
                   └── PointInstancer
                       └── Prototypes/<prototype>         copies of the input prims

network            input → pointinstancer1 → mz_create_parent_prim → output0
```

## Notes

- The parent prim is made by [[mz_create_parent_prim]].
- Positions, orientations, scales, velocities, accelerations and ids come from the points. Other point attributes become primvars.
- The source prims are hidden. Only the prototypes are copied into the instancer.
- Points are sampled at the current frame only.

## Open

- Built in SOPs or in LOPs with this HDA? The question is open in [[Instancing]].
- A scatter fragment's data file is `/Root`, untyped and carrying nothing, with the PointInstancer below. This HDA's output, `/<name>` with kind `group`, would have to sit under that `/Root`, and fragments carry no kind.
- The instancer is `/<name>/PointInstancer`, which the naming question in [[Instancing]] has to settle.
