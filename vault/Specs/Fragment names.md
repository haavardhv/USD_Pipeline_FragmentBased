---
type: spec
status: draft
summary: How a fragment is named, and how its name becomes the name of the prim it lands on.
---

# Fragment names

The `<name>` of a fragment. It is one token under the [[Filename grammar]]. Where it sits in a filename is in [[Published USD filenames]].

## Structure

```
fragment     <origin>[-<descriptor>]       env-column, set-alhambra-natural, test-0010-cam-a
material     mtl-<name>                    mtl-stone, mtl-pebbles
node graph   mtlf-<name>                   mtlf-flakes

landing      <name> minus the entity's name and its type prefix, in PascalCase,
             except a shot's camera, which always lands on Main
             set-alhambra-natural in set-alhambra    → Natural
             mtl-stone                               → Stone
```

## Notes

- A name is chosen when the fragment is created, usually after the entity it came from. It is never renamed to follow an entity.
- A descriptor taken from a prim name starts a new word at each capital, `CamA` → `cam-a`, so the name converts back to the landing prim's name.
- An asset's own material is `mtl-` plus the asset's name without its category: env-pebbles' is `mtl-pebbles`. A shared material is named for what it is: `mtl-stone`.
- A material that comes in versions is one fragment per version: `mtl-stone`, `mtl-stone-mossy`.
- Renaming a fragment is done with `rename.py` beside the [[Workbench]], which re-points every path to it.
