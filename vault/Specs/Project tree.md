---
type: spec
status: draft
summary: Where published files live in the project tree.
---

# Project tree

Published data, kept in SVN and reached through `$PROJECT` (see [[Environment variables]]). Working files are in the [[Work tree]]. What the files are called is in [[Published USD filenames]].

## Structure

```
$PROJECT/
├── <project>.mzproject               the project's own file, opened by the workbench   alhambra.mzproject
├── fragment_types.json               the fragment types, read by every tool
├── content/
│   ├── <project>/                    robot-film/
│   │   ├── assets/
│   │   │   └── [<sub-folder>/]
│   │   │       └── <asset>.usda      char-robot.usda
│   │   ├── sets/
│   │   │   └── <set>.usda            set-living-room.usda
│   │   ├── shots/
│   │   │   └── <sequence>/           kilo/
│   │   │       └── <shot>.usda       kilo-0010.usda
│   │   └── _fragments/
│   │       └── <type>/               geo/
│   │           └── <name>/           char-robot/
│   │               ├── front door, data files
│   │               └── tex/          mtl fragments only
│   ├── <other project>/              migrated from another project
│   └── library/                      shared by every project folder
├── houdini/
│   ├── otls/                         project-wide tools
│   ├── ocio/                         colour config
│   └── packages/                     project environment
└── docs/
```

## Notes

- `<project>.mzproject` is the file you open the project with, like a `.uproject` in Unreal Engine. It stands for `content/<project>/` by its own name. It holds nothing the tree already says, so it starts as `{}`, and a setting goes in only when a tool needs something no other file holds. A project without one still opens from any of its files.
- `content/` holds one folder per project, like the content folder in Unreal Engine. This project's own work goes in a folder named after it. Work migrated from another project keeps that project's folder, so its names never clash with ours.
- A project folder can be copied into another project unchanged, because the paths inside published files are relative (see [[File paths]]). Anything it points at outside itself, such as `library/`, has to come with it.
- An entity is always one file, the [[Entity file]], so entities have no folders. A fragment can grow, so every fragment keeps its own folder, even with one file in it.
- Fragments are sorted by type, never by entity. The folder name `_fragments` is set in `fragment_types.json`, and its underscore sorts it apart from the entity folders.
- A texture is data of the material that reads it, so it lives in that mtl fragment's `tex/`.
- `houdini/` and `docs/` belong to the whole project and stay outside `content/`.
- The sub-folder is optional, and only for assets.
- A file belongs here if anything resolves it by path. Otherwise it belongs in the work tree.

## Open

- Can sub-folders nest?
- Must asset and set names be unique across sub-folders?
- Must they be unique across project folders? Two `char-robot` assets would share an `assetInfo` name.
- Does `library/` hold its own `_fragments/`?
