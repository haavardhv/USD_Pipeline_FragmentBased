---
type: spec
status: draft
summary: The VariantSets an asset or a fragment can carry.
---

# VariantSet names

The VariantSets that fragments carry. Using the same names everywhere lets tools read and switch them.

## Structure

```
lodVariant        LOD0, LOD1, LOD2 ...              geo; LOD0 is the highest detail
damageVariant     pristine, damaged, destroyed      geo
lookVariant       one name per look, like clean, mossy                binding
lightVariant      one name per rig alternative, like day, night       lightrig
```

## Notes

- Each variant is one data file, and the fragment's front door holds the variant set and its default selection. See [[Fragments]].
- Modelling defines `lodVariant` and `damageVariant`. Lookdev defines `lookVariant`: each look is a complete set of material assignments. Lighting defines `lightVariant`: each variant is a complete rig.
- Variant names are letters and digits only.
- A set or shot picks another variant on the instance, in its placement, or in an edit, without touching the asset.
- Use a VariantSet for versions of one asset. Two different assets are two files.

## Open

- Is a season VariantSet needed, and what is it called?
- Alhambra's column publishes its damage states in a set called `model`. Rename it to `damageVariant`?
