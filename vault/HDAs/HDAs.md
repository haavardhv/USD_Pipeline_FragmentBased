---
type: meta
summary: Entry point to the pipeline's Houdini digital assets.
---

# HDAs

The digital assets the pipeline is built with. Each page describes one HDA as it is now: its interface, what it writes and the network inside it.

## Solaris

- [[mz_fragment_rop]]: publishes one data file of a fragment.
- [[mz_usd_loader]]: loads a published file as a sublayer or reference.
- [[mz_sopimport]]: SOP Import with everything but the SOP path fixed.
- [[mz_create_parent_prim]]: wraps a stage under one parent prim.
- [[mz_pointinstancer]]: builds a PointInstancer from SOP points and prototype prims.
- [[mz_usd_rop]]: publishes a block or an assembly of the block model, which fragments replaced.

## Copernicus

- [[mz_texture_rop]]: exports a texture into its mtl fragment.

## Notes

- All are in the `Havard::` namespace, at version `1.0`, except `mz_texture_rop`, whose `2.0` is the one for fragments.
- `mz_fragment_rop` and `mz_texture_rop` live in the pipeline repository, `USD_Pipeline_FragmentBased`, under `houdini/`: the `.hdalc` files, and their sources and build scripts in `houdini/src/`. Houdini finds them through `HOUDINI_OTLSCAN_PATH`.
- The others live in the Houdini tools repository, `S:\Mz_HDAs`.
- An HDA built from source is rebuilt with its build script after the source changes. The script saves into the repository.

## Open

- [[Project tree]] puts project-wide tools in `$PROJECT/houdini/otls/`. Install from the repository there?
- Should the namespace be the project's or studio's rather than a person's?
- The labels differ: `Mz USD Rop`, `MZ USD Loader`, `Mz_PointInstancer`.
