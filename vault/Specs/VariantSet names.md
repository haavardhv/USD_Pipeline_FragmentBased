---
type: spec
status: draft
summary: The standard VariantSets and the names of their variants.
---

# VariantSet names

The VariantSets an asset can carry. Using the same names on every asset lets tools read and switch them.

## Structure

```
lodVariant        LOD0, LOD1, LOD2 ...              LOD0 is the highest detail
damageVariant     pristine, damaged, destroyed
lookVariant       one name per look, like clean, mossy
```

## Notes

- Modelling defines `lodVariant` and `damageVariant`. Lookdev defines `lookVariant`: each look is a complete set of material assignments. The asset's assembly sets the default selection.
- Look names are letters and digits only.
- Layout and lighting can pick another variant in their own block, without touching the asset.
- Use a VariantSet for versions of one asset. Two different assets are two files.

## Open

- Is a season VariantSet needed, and what is it called?
