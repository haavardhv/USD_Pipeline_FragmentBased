---
type: meta
summary: Entry point to the vault, with the list of every spec.
---

# USD Pipeline

The source of truth for the Houdini Solaris and USD pipeline. How the vault is written is in [[Vault conventions]].

## Specs

**Structure**

- [[Project tree]]
- [[Work tree]]
- [[Entity file]]
- [[Fragments]]
- [[Asset scene graph]]
- [[World scene graph]]
- [[Instancing]]
- [[Stage metrics]]

**Naming**

- [[Filename grammar]]
- [[Entity names]]
- [[Fragment names]]
- [[Published USD filenames]]
- [[HIP filenames]]
- [[Texture filenames]]
- [[Prim names]]
- [[VariantSet names]]

**Environment**

- [[Environment variables]]
- [[File paths]]
- [[Colour configuration]]

**Export**

- [[Texture export]]

![[Specs.base]]

## Concepts

- [[Schemas]]
- [[Kind]]

## Karma

- [[Karma]]

## Rendering

- [[Rendering]]: where frames go, and the tool that renders them

## Tools

- [[HDAs]]: the Houdini digital assets
- [[Blender]]: the Blender add-on
- [[Workbench]]: the entity composer, fragment assembler and USD inspector
- [[Render queue]]: renders shots on one machine, with Karma or a Storm greybox

The tools and this vault live in one repository, `USD_Pipeline_FragmentBased`. Test projects stay outside it.

## Ideas

- [[Future ideas]]
