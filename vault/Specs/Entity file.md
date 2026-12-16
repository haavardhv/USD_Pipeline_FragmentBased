---
type: spec
status: draft
summary: What the one file of an asset, set or shot holds: composition only, written by the entity composer.
---

# Entity file

The one file per asset, set or shot. It holds the entity's identity and the list of fragments it uses, and no data of its own. Where it lives is in [[Project tree]], and what the fragments are is in [[Fragments]].

## Structure

```
asset   /Root            Xform, kind component, assetInfo name
          references     its fragments' front doors, strongest first: binding, geo

set     /World           the World scene graph's scopes, with their types and kinds
          /<Area>/<Name> one landing prim per referenced fragment: placement, scatter, light rig
                         kind group, references the fragment's front door

shot    subLayers        its edits, strongest first, then the set, always the weakest
        start, end       the frame range
        /World           landing prims for its own fragments: camera, placement, scatter, light rig
```

## Notes

- An entity file is written by the entity composer in the [[Workbench]], never by Houdini or Blender.
- It holds the [[Stage metrics]], a default prim (assets), variant selections, and the arcs that bring its fragments in. Nothing else.
- The entity keeps the structure fragments land on: each landing prim's kind, and the World scene graph's scopes. The fragment brings the type and the content.
- The composer writes `kind = group` on the landing prims of placement, scatter and light rig fragments, so the model hierarchy runs unbroken from `/World` to every placed asset. The kind belongs to the entity, never the fragment.
- Several layers of one kind sit side by side, each on its own landing prim: `/World/Environment/Architecture`, `/World/Environment/Dressing`, `/World/Lighting/Natural`.
- A fragment listed earlier wins over one listed later. In a shot, every edit is stronger than the set.
- In a shot, prims the set already defines are written as `over`, so the shot never retypes them.
- The composer refuses to save a file that holds anything it doesn't manage, so nothing is dropped silently.

## Open

- Can a set carry edits of its own, and what is their base?
- Does a shot that lands its own light rig replace the set's rig, or add to it?
