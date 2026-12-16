---
type: hda
status: draft
hda: Havard::Cop/mz_texture_rop::2.0
summary: The Copernicus ROP that exports a material's texture into its mtl fragment.
---

# mz_texture_rop

Writes its input image into an mtl fragment's `tex/` folder at a set resolution, in the colour space its channel needs.

## Structure

```
input 1          the image to export

project_root     default $PROJECT; must reach a fragment_types.json
name             an mtl fragment (menu of those that exist)        descriptor (optional)
type             bc | n | aormt | m | e | op | disp
resolution       128 | 256 | 512 | 1k | 2k | 4k | 8k
Advanced         bit_depth (half_float | 32_bit)     ociocolorspace (default ACEScg)
                 use_config_colourspace (Use OCIO Default)     color_managed
Render to Disk   message

output_path      <project_root>/_fragments/mtl/<name>/tex/<name>[_<descriptor>]_<type>_<resolution>.exr

network          input → resample1 (square, resolution) → rop_image1    writes output_path
```

## Notes

- Names follow [[Texture filenames]] and the file settings follow [[Texture export]]. Names are checked against [[Fragment names]] and [[Filename grammar]].
- Changing Type sets Color Managed and Bit Depth to match the channel. Render to Disk stays disabled until every check passes, and the failures are listed in Message.
- `bc` and `e` are written in ACEScg. With Use OCIO Default on, the config's own colour space for an EXR is used instead, looked up again whenever the scene opens. Raw channels are written without conversion.
- Project Root must start with a variable, as [[File paths]] asks.
- No `.rat` is made.
- 1.0 is kept unchanged for work files on the block model's tree. `migrate_to_fragment_rop.py` switches a work file's 1.0 nodes to 2.0.
- The `.hdalc` is built from `houdini/src/mz_texture_rop/` in the repository, starting from a copy of 1.0's definition.

## Open

- No UDIMs. [[Texture filenames]] allows `.<udim>`, but the path never adds one and the inner ROP has UDIM output off.
- The Signature parameter is not connected to anything.
