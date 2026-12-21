"""The mesh side of Create proxy: arrays in, arrays out, no USD and no GUI (proxy.py reads and writes the files).

A mesh here is (points (n,3), counts (f,), indices (sum of counts,)), as in UsdGeomMesh, wound right-handed.

    decimate        quadric edge collapse to a share of the triangles (fast-simplification)
    quad_remesh     new, even quads over the shape: QuadriFlow, inside the Blender that's installed
    unsubdivide     takes subdivision levels back out: every 2x2 patch of quads becomes one again
    normals         smooth normals, split where faces meet at more than an angle
"""
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------------------------------- basics
def triangles(counts, idx):
    """(triangles (m,3), the face each came from), fan-triangulated with the winding kept."""
    counts, idx = np.asarray(counts), np.asarray(idx)
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]]).astype(np.int64)
    tris, owner = [np.zeros((0, 3), np.int64)], [np.zeros(0, np.int64)]
    for k in range(3, int(counts.max()) + 1 if len(counts) else 0):
        faces = np.nonzero(counts == k)[0]
        if not len(faces):
            continue
        s = starts[faces]
        for i in range(1, k - 1):
            tris.append(np.stack([idx[s], idx[s + i], idx[s + i + 1]], axis=1))
            owner.append(faces)
    return np.concatenate(tris), np.concatenate(owner)


def triangle_total(counts):
    return int(np.maximum(np.asarray(counts) - 2, 0).sum())


def flip(counts, idx):
    """The same faces wound the other way."""
    counts, idx = np.asarray(counts), np.asarray(idx)
    ends = np.cumsum(counts)
    owner = np.repeat(np.arange(len(counts)), counts)
    return idx[(ends[owner] - 1) - (np.arange(len(idx)) - (ends - counts)[owner])]


def compact(points, idx):
    """Without the points no face uses."""
    used, new = np.unique(idx, return_inverse=True)
    return points[used], new.reshape(-1)


def _parts(n, counts, idx):
    """The connected part each point belongs to, as the lowest point index in it."""
    label = np.arange(n)
    ends = np.cumsum(counts)
    nxt = np.arange(len(idx)) + 1
    nxt[ends - 1] = ends - counts
    a, b = idx, idx[nxt]
    while True:
        low = np.minimum(label[a], label[b])
        new = label.copy()
        np.minimum.at(new, label[a], low)
        np.minimum.at(new, label[b], low)
        while True:                                  # follow each label to the end of its chain
            hop = new[new]
            if (hop == new).all():
                break
            new = hop
        if (new == label).all():
            return label
        label = new


# ---------------------------------------------------------------------------------------- decimate
def decimator():
    try:
        import fast_simplification
        return fast_simplification
    except ImportError:
        raise ImportError("Create proxy needs the fast-simplification package, which isn't in the workbench's "
                          "Python yet. Run setup_viewport.bat again (or setup.bat, whichever you installed with), "
                          f"or: \"{sys.executable}\" -m pip install --no-deps fast-simplification")


def decimate(points, counts, idx, keep, borders=False):
    tris, _ = triangles(counts, idx)
    if len(tris) >= 8 and keep < 0.999:
        points, tris = decimator().simplify(np.asarray(points, np.float64), tris.astype("int32"),
                                            target_reduction=1.0 - keep, preserve_border=borders)
    return points, np.full(len(tris), 3), np.asarray(tris).ravel()


# ---------------------------------------------------------------------------------------- quad remesh
def blender():
    """The Blender to run QuadriFlow in: MZ_BLENDER, or the newest one installed. "" when there is none."""
    own = os.environ.get("MZ_BLENDER", "")
    if own:
        return own if os.path.isfile(own) else ""
    found = glob.glob(os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Blender Foundation",
                                   "Blender *", "blender.exe"))
    def version(p):
        return tuple(int(n) for n in re.findall(r"\d+", os.path.basename(os.path.dirname(p))))
    return max(found, key=version) if found else ""


def quad_remesh(meshes, keep, sharp=False, borders=False):
    """[(points, counts, idx)] remeshed as quads, each to about keep of its triangles (a quad counts as two).
    One Blender does them all. Returns ([a mesh, or None where QuadriFlow refused], why it did)."""
    exe = blender()
    if not exe:
        raise ValueError("Quad remesh runs Blender's QuadriFlow, and no Blender was found. Install it, or set "
                         "MZ_BLENDER to blender.exe.")
    with tempfile.TemporaryDirectory(prefix="mz-quads-", ignore_cleanup_errors=True) as d:
        jobs = []
        for i, (p, c, x) in enumerate(meshes):
            np.savez(os.path.join(d, f"{i}.npz"), p=np.asarray(p, np.float32), c=c, i=x)
            jobs.append(max(4, int(round(triangle_total(c) * keep / 2))))
        with open(os.path.join(d, "job.json"), "w", encoding="utf-8") as f:
            json.dump({"faces": jobs, "sharp": bool(sharp), "borders": bool(borders)}, f)
        run = subprocess.run([exe, "--background", "--factory-startup", "--python-exit-code", "1", "--python",
                              os.path.join(HERE, "quad_remesh_blender.py"), "--", d],
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out = []
        for i in range(len(meshes)):
            path = os.path.join(d, f"{i}.out.npz")
            if not os.path.exists(path):
                out.append(None)
                continue
            with np.load(path) as z:
                out.append((z["p"].astype(np.float64), z["c"].astype(np.int64), z["i"].astype(np.int64)))
        why = [l.strip().removeprefix("Warning: ") for l in run.stdout.splitlines() if "QuadriFlow:" in l and "trying" not in l or "Error" in l]
        return out, (why[-1] if why else f"Blender ended with code {run.returncode}") if None in out else ""


# ---------------------------------------------------------------------------------------- un-subdivide
def _pair_triangles(points, counts, idx, which):
    """Join triangles of the faces in which (a mask) two by two into quads, the squarest pairs first."""
    starts = np.cumsum(counts) - counts
    tf = np.nonzero(which & (counts == 3))[0]
    if len(tf) < 2:
        return counts, idx
    t = idx[starts[tf][:, None] + np.arange(3)]
    n = len(tf)
    a, b, c = t.ravel(), t[:, [1, 2, 0]].ravel(), t[:, [2, 0, 1]].ravel()     # edge a-b, opposite c
    face = np.repeat(np.arange(n), 3)
    order = np.lexsort((np.maximum(a, b), np.minimum(a, b)))
    lo, hi = np.minimum(a, b)[order], np.maximum(a, b)[order]
    same = (lo[1:] == lo[:-1]) & (hi[1:] == hi[:-1])
    lonely = same & ~np.r_[False, same[:-1]] & ~np.r_[same[1:], False]          # exactly two faces on it
    e, f = order[:-1][lonely], order[1:][lonely]
    ok = a[e] == b[f]                                                           # and wound the same way
    e, f = e[ok], f[ok]
    q = np.stack([a[e], c[f], b[e], c[e]], axis=1)                              # the quad they'd make
    P = points[q]
    side = np.roll(P, -1, axis=1) - P
    side /= np.maximum(np.linalg.norm(side, axis=2, keepdims=True), 1e-20)
    cost = np.abs((side * np.roll(side, -1, axis=1)).sum(axis=2)).max(axis=1)   # 0: every corner is square
    free = np.ones(n, bool)
    chosen = []
    alive = np.nonzero(cost < 0.9)[0]
    rank = np.empty(len(cost), np.int64)
    rank[np.argsort(cost, kind="stable")] = np.arange(len(cost))
    while len(alive):                                # each round, take the pairs both triangles like best
        best = np.full(n, len(cost))
        np.minimum.at(best, face[e[alive]], rank[alive])
        np.minimum.at(best, face[f[alive]], rank[alive])
        take = alive[(best[face[e[alive]]] == rank[alive]) & (best[face[f[alive]]] == rank[alive])]
        chosen.append(take)
        free[face[e[take]]] = free[face[f[take]]] = False
        alive = alive[free[face[e[alive]]] & free[face[f[alive]]]]
    chosen = np.concatenate(chosen) if chosen else np.zeros(0, np.int64)
    gone = np.zeros(len(counts), bool)
    gone[tf[~free]] = True
    keep = ~np.repeat(gone, counts)
    return np.concatenate([counts[~gone], np.full(len(chosen), 4)]), np.concatenate([idx[keep], q[chosen].ravel()])


def _exact_centres(faces, of_point, border, start):
    """For the part face start is in: ({centre points}, {edge points}) when it's a subdivided mesh, else None.
    In one, every quad runs corner, edge, centre, edge, so one quad's labels settle its whole part's."""
    first = faces[start]
    best = None
    for turn in range(4):
        label = {first[turn]: 0, first[(turn + 1) % 4]: 1, first[(turn + 2) % 4]: 2, first[(turn + 3) % 4]: 1}
        todo, seen, ok = [start], {start}, True
        while todo and ok:
            f = todo.pop()
            for v in faces[f]:
                for g in of_point[v]:
                    if g in seen:
                        continue
                    q = faces[g]
                    if len(q) != 4:
                        ok = False
                        break
                    at = [label.get(p) for p in q]
                    # one known corner or centre, or two edge points, isn't enough unless it fixes the turn
                    k = next((i for i in range(4) if at[i] in (0, 2)), None)
                    if k is None:
                        continue                     # reached again through a neighbour that knows more
                    want = {k: at[k], (k + 1) % 4: 1, (k + 2) % 4: 2 - at[k], (k + 3) % 4: 1}
                    if any(at[i] is not None and at[i] != want[i] for i in range(4)):
                        ok = False
                        break
                    for i in range(4):
                        label[q[i]] = want[i]
                    seen.add(g)
                    todo.append(g)
                if not ok:
                    break
        if not ok:
            continue
        good = all((len(of_point[v]) == (2 if border[v] else 4)) if l == 1 else not (l == 2 and border[v])
                   for v, l in label.items())
        if good:
            centres = [v for v, l in label.items() if l == 2]
            odd = sum(1 for v in centres if len(of_point[v]) != 4)
            if best is None or odd < best[0]:
                best = (odd, set(centres), {v for v, l in label.items() if l == 1})
            if odd == 0:
                break
    return best and best[1:]


def _centres(faces, of_point, border, inside, n):
    """Points to take out where the mesh wasn't subdivided: every other one along its rows, wherever its rows
    are regular, starting again where they aren't. No two share a face."""
    used = [not i for i in inside]
    around = [None] * n

    def ring(v):
        if around[v] is None:
            s = set()
            for f in of_point[v]:
                q = faces[f]
                i = q.index(v)
                s.add(q[i - 1])
                s.add(q[(i + 1) % len(q)])
            around[v] = s
        return around[v]

    def fits(v):                                     # the face it leaves has at most eight corners
        return not border[v] and 3 <= len(of_point[v]) <= 6 and not any(used[f] for f in of_point[v]) and \
            sum(len(faces[f]) - 2 for f in of_point[v]) <= 8
    out = []
    for regular in (True, False):                    # start from regular points, then fill in what's left
        for seed in range(n):
            if not of_point[seed] or (regular and len(of_point[seed]) != 4) or not fits(seed):
                continue
            todo = [seed]
            at = 0
            while at < len(todo):
                v = todo[at]
                at += 1
                if not fits(v):
                    continue
                out.append(v)
                mine = set()
                for f in of_point[v]:
                    used[f] = True
                    mine.update(faces[f])
                for e in ring(v):
                    if len(of_point[e]) == 4 and not border[e]:
                        far = [w for w in ring(e) if w not in mine]
                        if len(far) == 1:
                            todo.append(far[0])
    return out


def _unsubdivide_once(points, counts, idx):
    n = len(points)
    part = _parts(n, counts, idx)
    owner = np.repeat(np.arange(len(counts)), counts)
    face_part = part[idx[np.cumsum(counts) - counts]]
    tri_share = np.bincount(face_part, weights=counts == 3, minlength=n) / \
        np.maximum(np.bincount(face_part, minlength=n), 1)
    counts, idx = _pair_triangles(points, counts, idx, tri_share[face_part] > 0.6)   # a triangulated part
    ends = np.cumsum(counts)
    owner = np.repeat(np.arange(len(counts)), counts)
    nxt = np.arange(len(idx)) + 1
    nxt[ends - 1] = ends - counts
    a, b = idx, idx[nxt]
    edge = np.minimum(a, b) * n + np.maximum(a, b)
    _, inv, uses = np.unique(edge, return_inverse=True, return_counts=True)
    odd = uses[inv.reshape(-1)] != 2                                     # open or non-manifold
    border = np.zeros(n, bool)
    border[a[odd]] = border[b[odd]] = True
    flat = idx.tolist()
    faces = [flat[s:e] for s, e in zip((ends - counts).tolist(), ends.tolist())]
    order = np.argsort(idx, kind="stable")
    cuts = np.cumsum(np.bincount(idx, minlength=n)).tolist()
    own = owner[order].tolist()
    of_point = [own[s:e] for s, e in zip([0] + cuts[:-1], cuts)]
    border = border.tolist()

    face_part = part[idx[ends - counts]]
    quads = np.bincount(face_part, weights=counts != 4, minlength=n) == 0
    first = {}
    for f, p in enumerate(face_part.tolist()):
        first.setdefault(p, f)
    centres, drop, exact = [], set(), set()
    for p, f in first.items():
        if quads[p]:
            r = _exact_centres(faces, of_point, border, f)
            if r:
                centres.extend(r[0])
                drop |= r[1]
                exact.add(p)
    rest = ~np.isin(face_part, list(exact)) if exact else np.ones(len(faces), bool)
    if rest.any():
        centres.extend(_centres(faces, of_point, border, rest.tolist(), n))

    dead = [False] * len(faces)
    made = []
    for v in centres:                                # the faces around a centre become one
        after = {}
        for f in of_point[v]:
            q = faces[f]
            i = q.index(v)
            chain = q[i + 1:] + q[:i]
            after[chain[0]] = chain
        at = start = next(iter(after))
        loop, steps = [], 0
        while at in after and steps <= len(after):
            chain = after[at]
            loop.extend(chain[:-1])
            at = chain[-1]
            steps += 1
            if at == start:
                break
        if at != start or steps != len(after) or len(set(loop)) != len(loop):
            continue                                 # folded onto itself here: left as it is
        for f in of_point[v]:
            dead[f] = True
        made.append(loop)
    faces = [f for f, d in zip(faces, dead) if not d] + made
    times = np.bincount(np.fromiter((v for f in faces for v in f), np.int64), minlength=n).tolist()
    in_exact = np.isin(part, list(exact)).tolist() if exact else [False] * n
    # An edge point is left over once it only sits between two others: inside the mesh, two faces share it;
    # on an open edge, all its faces became one.
    for v in range(n):
        if not in_exact[v] and (times[v] == 2 and not border[v] or
                                times[v] == 1 and border[v] and len(of_point[v]) > 1):
            drop.add(v)
    out = []
    held = set()
    for f in faces:                                  # a face keeps three corners: those points stay everywhere
        if sum(v not in drop for v in f) < 3:
            need = 3 - sum(v not in drop for v in f)
            held.update([v for v in f if v in drop][:need])
    drop -= held
    for f in faces:
        g = [v for v in f if v not in drop]
        if len(g) >= 3:
            out.append(g)
    counts = np.array([len(f) for f in out])
    p, idx = compact(points, np.fromiter((v for f in out for v in f), np.int64))
    return p, counts, idx, len(exact), len(first)


def _ears(loop, P):
    """A face's loop as triangles, cutting off the roundest corner that points outwards, one by one."""
    P = P - P.mean(0)
    N = np.cross(P, P[list(range(1, len(P))) + [0]]).sum(0)
    drop = int(np.abs(N).argmax())                   # flat, looking down the face's main axis
    u, w = [(1, 2), (2, 0), (0, 1)][drop]
    sign = 1.0 if N[drop] >= 0 else -1.0
    xy = [(x * sign, y) for x, y in P[:, [u, w]].tolist()]
    cross = lambda a, b, c: (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    out = []
    left = list(range(len(loop)))
    while len(left) > 3:
        n = len(left)
        best, at = -1e30, 0
        for k in range(n):
            a, b, c = xy[left[k - 1]], xy[left[k]], xy[left[(k + 1) % n]]
            size = sum((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 for p, q in ((a, b), (b, c), (c, a)))
            shape = cross(a, b, c) / (size or 1e-30)
            if shape <= best:
                continue
            if shape > 0 and any(cross(a, b, q) >= 0 and cross(b, c, q) >= 0 and cross(c, a, q) >= 0
                                 for q in (xy[left[j]] for j in range(n) if j not in (k, (k - 1) % n, (k + 1) % n))):
                continue
            best, at = shape, k
        out.append((loop[left[at - 1]], loop[left[at]], loop[left[(at + 1) % n]]))
        del left[at]
    out.append(tuple(loop[k] for k in left))
    return out


def _split_large(points, counts, idx):
    """Faces of more than four corners as quads and triangles: a bent or hollow one draws wrong whole."""
    big = counts > 4
    if not big.any():
        return counts, idx
    ends = np.cumsum(counts)
    small = ~np.repeat(big, counts)
    tris = []
    for f in np.nonzero(big)[0].tolist():
        loop = idx[ends[f] - counts[f]:ends[f]].tolist()
        tris.extend(_ears(loop, points[loop]))
    c = np.concatenate([counts[~big], np.full(len(tris), 3)])
    i = np.concatenate([idx[small], np.array(tris, np.int64).ravel()])
    return _pair_triangles(points, c, i, np.arange(len(c)) >= int((~big).sum()))


def unsubdivide(points, counts, idx, levels):
    """levels of subdivision taken out. Returns (points, counts, idx, exact): exact is whether every level came
    out whole, so the result is the mesh that was subdivided. Elsewhere it's an approximation that keeps the
    flow of the quads. Stops early when nothing is left to take out."""
    counts, idx = np.asarray(counts, np.int64), np.asarray(idx, np.int64)
    exact = True
    for _ in range(levels):
        p, c, i, whole, parts = _unsubdivide_once(points, counts, idx)
        if len(c) >= len(counts):
            break
        exact = exact and whole == parts
        points, counts, idx = p, c, i
    if not exact:
        counts, idx = _split_large(points, counts, idx)
    return points, counts, idx, exact


# ---------------------------------------------------------------------------------------- normals
def smooth_normals(points, counts, idx, angle=180.0):
    """(normals, "vertex" or "faceVarying"): each corner averages the faces around its point that turn less
    than angle from its own, weighted by their corner angle. At 180 every face counts, so one normal per
    point is enough. Points in the same place count as one, so a seam in the mesh doesn't show."""
    points = np.asarray(points, np.float64)
    counts, idx = np.asarray(counts), np.asarray(idx)
    ends = np.cumsum(counts)
    at = np.arange(len(idx))
    owner = np.repeat(np.arange(len(counts)), counts)
    nxt, prv = at + 1, at - 1
    nxt[ends - 1] = ends - counts
    prv[ends - counts] = ends - 1
    P = points[idx]
    fn = np.zeros((len(counts), 3))
    np.add.at(fn, owner, np.cross(P, P[nxt]))        # Newell: right for any polygon
    # about the face's own middle, so a small face far from the origin keeps its precision
    mid = np.zeros((len(counts), 3))
    np.add.at(mid, owner, P)
    mid /= counts[:, None]
    L = P - mid[owner]
    fn[:] = 0
    np.add.at(fn, owner, np.cross(L, L[nxt]))
    unit = lambda v: v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-30)
    fn = unit(fn)
    u, w = unit(P[nxt] - P), unit(P[prv] - P)
    weight = np.arccos(np.clip((u * w).sum(1), -1, 1))
    _, place = np.unique(points, axis=0, return_inverse=True)
    spot = place.reshape(-1)[idx]
    m = int(spot.max()) + 1
    if angle >= 179.99:
        total = np.zeros((m, 3))
        np.add.at(total, spot, fn[owner] * weight[:, None])
        bad = np.linalg.norm(total, axis=1) < 1e-9
        if bad.any():                                # faces that cancel out: take one of them
            total[spot[::-1]] = np.where(bad[spot[::-1], None], fn[owner[::-1]], total[spot[::-1]])
        return unit(total)[place.reshape(-1)], "vertex"
    order = np.argsort(spot, kind="stable")
    many = np.bincount(spot, minlength=m)
    first = np.cumsum(many) - many
    cos = np.cos(np.radians(angle))
    out = np.zeros((len(idx), 3))
    for k in range(int(many.max())):                 # the k-th face around every corner's point
        c = np.nonzero(many[spot] > k)[0]
        other = order[first[spot[c]] + k]
        near = (fn[owner[c]] * fn[owner[other]]).sum(1) >= cos - 1e-9
        out[c[near]] += fn[owner[other[near]]] * weight[other[near], None]
    none = np.linalg.norm(out, axis=1) < 1e-9
    out[none] = fn[owner[none]]
    return unit(out), "faceVarying"
