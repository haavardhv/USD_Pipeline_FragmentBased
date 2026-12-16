---
type: spec
status: draft
summary: The units, up axis and timing every published layer states.
---

# Stage metrics

Layer metadata that has to agree across every published file. A mismatch gives no error, only a wrong size or a wrong speed.

## Structure

```
upAxis                "Y"
metersPerUnit         1                           one unit is one metre
timeCodesPerSecond    the project frame rate

startTimeCode         the shot's first frame      shot layers only
endTimeCode           the shot's last frame       shot layers only
```

## Notes

- Every published layer states the up axis, the units and the frame rate: every entity file, front door and data file.
- USD's own default is centimetres, so `metersPerUnit` has to be authored. It cannot be left out.
- The shot's frame range is authored in the shot's [[Entity file]]. A fragment states its own range only when it is animated, like a camera.
- In Solaris, all of these are set on the Configure Layer LOP. The entity composer copies them into the files it writes.

## Open

- Where are per-project values recorded, such as the frame rate and the sequence codes?
