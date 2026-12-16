# mz_texture_rop 2.0

`Havard::mz_texture_rop::2.0` is the Copernicus texture exporter for the fragment system. It writes its input image to the material's fragment:

```
<project root>/_fragments/mtl/<name>/tex/<name>[_<descriptor>]_<type>_<resolution>.exr
```

A texture is data of the material that reads it, so it lives in that mtl fragment's folder. The fragments folder's name comes from `fragment_types.json` (`fragments_folder`).

## What changed from 1.0

- **The output path** goes to the mtl fragment's `tex/`, not `assets/[<sub>/]<asset>/tex/`.
- **Name** is the mtl fragment's name (`mtl-stone`, or `mtl-pebbles` for env-pebbles' own material). Its menu lists the mtl fragments that exist.
- **Sub Folder** is gone: fragments are sorted by type, not by folder.
- **A missing registry** is a check: Project Root must reach a `fragment_types.json`.
- **Colour space is set, not inherited.** Base colour and emission are written in **ACEScg**, the working space in the vault's Colour configuration. 1.0 left it on Automatic, which wrote whatever the active OCIO config calls scene-linear; the existing textures came out `lin_rec709`. The colour space menu is editable and starts at ACEScg; the **Use OCIO Default** toggle next to it hands the choice to the OCIO config: the greyed-out menu then shows, and the ROP writes, the colour space the config gives an EXR (its file rules, else `scene_linear`). It's looked up again whenever the scene opens. The ROP looks up the config's own name for ACEScg (`ACEScg`, `ACES - ACEScg`, `acescg`). If the config has none, Render to Disk stays disabled and Message says why. Raw channels (`n`, `aormt`, `m`, `op`, `disp`) are written without a colour conversion either way.
- **Unchanged:** the inner network (input → resample → ROP Image), the type, resolution, colour management and bit-depth rules, and Render to Disk staying disabled until every check passes.
- **No `.rat` conversion.** 1.0's docstring and vault page describe one, but it wasn't hooked up in 1.0 either.

1.0 is left as it was, so work files on the old tree keep writing where they did.

## Files

| File | What it is |
|---|---|
| `texture_rules.py` | Names, the output path and the checks. No Houdini, so it's tested outside it. |
| `texture_rop_module.py` | The Houdini side: the output-path expression, the Name menu, Message and the type callback. |
| `build_mz_texture_rop.py` | Builds `cop_Havard--mz_texture_rop-2.0.hdalc`, starting from a copy of 1.0's definition. |

## Build

```
exec(open(r"V:/Projects_Havard/2026/USD_RND/USD_Pipeline_FragmentBased/houdini/src/mz_texture_rop/build_mz_texture_rop.py").read())
```

Then `migrate_to_fragment_rop.py` (in `src/mz_fragment_rop`) switches every 1.0 node in a work file to 2.0. It keeps the parameters and sets Name to the mtl fragment. Running it again on an already-migrated scene only does this step.

## Tested

The six texture exports in `workfile_havard_v003` (three for `mtl-stone`, three for Pebbles as `mtl-pebbles`) produce exactly the paths where `content_demo` holds those textures, and pass every check. A wrong name, a bad descriptor, the wrong colour management, an absolute project root and a missing registry are all refused with their reasons. The asset build itself is untested, because there's no Houdini where it was written.
