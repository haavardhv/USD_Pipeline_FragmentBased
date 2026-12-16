"""Build a structure-only copy of ALab.

usage: python -I alab_skeleton.py <netflix_demo_project_dir> <dest_dir>

- .usda files are copied byte for byte.
- .usd / .usdc layers keep every prim, arc, variant, property and metadata,
  but arrays longer than MAXLEN become empty arrays, and time samples are cut
  to the first and last sample. .usd is written as text, .usdc stays crate.
  Extents, token and string arrays are kept when short.
- Every other file is listed in OMITTED_FILES.txt with its size, not copied.
The source is opened as anonymous layers and never saved.
"""
import os, sys, shutil, time
from concurrent.futures import ProcessPoolExecutor

MAXLEN = 16
READ_TYPES = {"token[]", "string[]", "asset[]"}


def big(v):
    return hasattr(v, "__len__") and not isinstance(v, str) and len(v) > MAXLEN


def strip_one(job):
    try:
        return _strip_one(job)
    except Exception as e:  # report, keep going
        return (job[0], f"{type(e).__name__}: {e}".splitlines()[0][:200])


def _strip_one(job):
    src, dst = job
    from pxr import Sdf
    ext = os.path.splitext(src)[1].lower()
    layer = Sdf.Layer.OpenAsAnonymous(src)
    if layer is None:
        return (src, "could not open")
    attrs = []

    def visit(p):
        if p.IsPropertyPath():
            s = layer.GetPropertyAtPath(p)
            if isinstance(s, Sdf.AttributeSpec):
                attrs.append(s)
    layer.Traverse(Sdf.Path.absoluteRootPath, visit)

    stripped = 0
    for s in attrs:
        tn = s.typeName
        is_arr = tn.isArray
        readable = True  # read every value; keep arrays of MAXLEN or fewer
        if is_arr and s.HasDefaultValue():
            if readable:
                v = s.default
                if big(v):
                    s.default = tn.defaultValue
                    stripped += 1
            else:
                s.default = tn.defaultValue
                stripped += 1
        times = layer.ListTimeSamplesForPath(s.path)
        if times:
            keep = sorted({times[0], times[-1]})
            vals = {}
            for t in keep:
                if readable:
                    v = layer.QueryTimeSample(s.path, t)
                    if is_arr and big(v):
                        v = tn.defaultValue
                else:
                    v = tn.defaultValue
                vals[t] = v
            s.ClearInfo("timeSamples")
            for t, v in vals.items():
                layer.SetTimeSample(s.path, t, v)
            stripped += 1
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    args = {"format": "usda"} if ext == ".usd" else {}
    ok = layer.Export(dst, args=args)
    return (src, None if ok else "export failed")


def main():
    project, dest = map(os.path.abspath, sys.argv[1:3])
    alab = os.path.join(project, "ALab")
    out_alab = os.path.join(dest, "ALab")
    if os.path.exists(dest) and os.listdir(dest):
        sys.exit(f"{dest} is not empty")
    os.makedirs(out_alab, exist_ok=True)

    jobs, omitted, copied = [], [], 0
    for dp, dn, fn in os.walk(alab):
        dn.sort()
        for f in sorted(fn):
            src = os.path.join(dp, f)
            rel = os.path.relpath(src, alab)
            dst = os.path.join(out_alab, rel)
            ext = os.path.splitext(f)[1].lower()
            if ext == ".usda":
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
                copied += 1
            elif ext in (".usd", ".usdc"):
                jobs.append((src, dst))
            else:
                omitted.append((rel.replace("\\", "/"), os.path.getsize(src)))
    print(f"copied {copied} usda, stripping {len(jobs)} layers, omitting {len(omitted)} files", flush=True)

    # docs that travel with it
    for rel in ("README.md", "LICENSE.md", "ALab vs USD Pipeline.md", "ALab fragments explained.md"):
        s = os.path.join(project, rel)
        if os.path.exists(s):
            shutil.copy2(s, os.path.join(dest, rel))
    for sub, exts in (("docs/src/pages", (".md",)), ("docs/public", (".svg",))):
        sd = os.path.join(project, sub)
        if os.path.isdir(sd):
            od = os.path.join(dest, sub)
            os.makedirs(od, exist_ok=True)
            for f in os.listdir(sd):
                if f.lower().endswith(exts):
                    shutil.copy2(os.path.join(sd, f), os.path.join(od, f))

    t0, fails = time.time(), []
    with ProcessPoolExecutor(max_workers=6) as ex:
        for i, (src, err) in enumerate(ex.map(strip_one, jobs, chunksize=4), 1):
            if err:
                fails.append((os.path.relpath(src, alab), err))
            if i % 200 == 0:
                print(f"  {i}/{len(jobs)} layers, {time.time()-t0:.0f}s", flush=True)
    print(f"stripped {len(jobs)-len(fails)} layers in {time.time()-t0:.0f}s, {len(fails)} failed", flush=True)
    for f in fails:
        print("  FAILED", *f)

    with open(os.path.join(dest, "OMITTED_FILES.txt"), "w", encoding="utf-8") as fh:
        fh.write("# Files left out of ALab_structure: path relative to ALab/, size in bytes\n")
        for rel, size in omitted:
            fh.write(f"{rel}\t{size}\n")
        for rel, err in fails:
            fh.write(f"{rel.replace(chr(92), '/')}\tSTRIP FAILED: {err}\n")


if __name__ == "__main__":
    main()
