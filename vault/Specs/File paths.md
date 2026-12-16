---
type: spec
status: draft
summary: Which kind of path is used in a HIP parameter and which inside a published USD file.
---

# File paths

How one file points at another. The rule differs on each side of a publish.

## Structure

```
In a HIP parameter          $PROJECT/content/robot-film/assets/char-robot.usda

Inside a published USD      @../_fragments/geo/char-robot/char-robot_geo.usda@
                            @./char-robot_geo_lod0_render.usdc@
                            @../../sets/set-living-room.usda@
```

## Notes

- A HIP parameter uses the [[Environment variables]].
- A path inside a published USD file is relative to that file. Solaris writes it that way on export, and the entity composer and the fragment assembler write it that way too.
- USD does not expand environment variables, so a variable written into a published file only resolves inside Houdini.
- No absolute path appears on either side.
