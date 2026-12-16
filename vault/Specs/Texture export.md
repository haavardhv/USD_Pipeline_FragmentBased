---
type: spec
status: draft
summary: The EXR settings and colour spaces textures are written with.
---

# Texture export

How the texture exporters write a texture. The names are in [[Texture filenames]].

## Structure

```
file          OpenEXR, scanline, no mip-maps
compression   ZIP                  every channel
bit depth     half float           bc, e, n, aormt, m, op
              32-bit float         disp
colour space  ACEScg               bc, e
              raw, no conversion   n, aormt, m, op, disp
```

## Notes

- No `.rat` is written. Only Houdini and Karma read `.rat`, and published textures are read by other programs too. How Karma handles an EXR is in [[Karma textures]].
- The colour space is set, not inherited: [[mz_texture_rop]] writes `bc` and `e` in ACEScg, the working space in [[Colour configuration]]. It can hand the choice to the OCIO config instead.
- Compression is lossless. Lossy EXR compression (DWAA, DWAB, B44, Pxr24) is not used.

## Open

- Karma converts an untiled EXR to `.rat` when a render starts. Does that cost matter on the farm, or should EXRs be written tiled and mip-mapped?
