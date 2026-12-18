---
type: meta
summary: Entry point to how shots become frames: where frames go and the tool that renders them.
---

# Rendering

From a composed shot to frames on disk. The renderer itself, and how we run it, is in [[Karma]].

## Specs

- [[Render output]]

## Tools

- [[Render queue]]: renders shots on one machine, with Karma or a Storm greybox.

## Notes

- A shot renders with the render settings it sublayers, as `render` fragments ([[Fragments]]), and always through its camera at `/World/Cameras/Main` ([[World scene graph]]).
