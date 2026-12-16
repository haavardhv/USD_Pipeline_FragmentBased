---
type: spec
status: draft
summary: The names of entity files, fragment files, front doors and variant files.
---

# Published USD filenames

The names of published USD files. Where they live is in [[Project tree]].

## Structure

```
entity         <entity>.usda                                       char-robot.usda, kilo-0010.usda
fragment       <name>_<type>.<ext>                                 mtl-stone_mtl.usda, test-0010-cam-a_camera.usdc
front door     <name>_<type>.usda                                  env-column_geo.usda
variant file   <name>_<type>_<variant | default>[_<purpose>].<ext> env-column_geo_pristine_render.usdc
                                                                   env-column_binding_mossy.usda

ext            usdc   geo, scatter, camera, edit
               usda   every other type, every front door and every entity
purpose        render | proxy                                      geo and scatter only
```

`<entity>` is from [[Entity names]], `<name>` from [[Fragment names]] and `<type>` from [[Fragments]].

## Notes

- A published filename never carries a version or an artist. SVN holds the history.
- A fragment with one file has only `<name>_<type>`, and that file is the data. With variant files beside it, the same name is its front door.
- `<variant>` is the variant's name, lowercased, or `default` when the fragment has no variant set. `default`, `render` and `proxy` are never variant names.
- Which file a variant file is also lives in its metadata. Tools read the metadata, people read the name.
- Changing a file's extension counts as renaming it.
