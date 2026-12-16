---
type: spec
status: draft
summary: The filename pattern for textures, with the channel and resolution tokens.
---

# Texture filenames

The name of a texture in an mtl fragment's `tex/` folder. It follows the [[Filename grammar]].

## Structure

```
<name>[_<descriptor>]_<channel>_<resolution>[.<udim>].<ext>

mtl-stone_bc_4k.exr
mtl-robot_body_n_2k.exr
mtl-robot_aormt_4k.1001.exr

channel       bc       base colour                      colour-managed
              n        normal                           raw
              aormt    AO, roughness, metalness (RGB)   raw
              m        mask                             raw
              e        emission                         colour-managed
              op       opacity                          raw
              disp     displacement                     raw
resolution    128 | 256 | 512 | 1k | 2k | 4k | 8k
ext           exr
```

## Notes

- `<name>` is the mtl fragment's name from [[Fragment names]].
- The channel list is closed. The channel also decides the texture's colour space.
- `aormt` is always AO in red, roughness in green and metalness in blue.
- `disp` is in scene units, not normalised. `op` and `m` are single-channel.
- The resolution list is closed. Below 1k the token is the pixel count.
- Materials point at the `.exr`. How it is written is in [[Texture export]].
