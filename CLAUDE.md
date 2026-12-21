# Working on this repository

This repo is Myreze's research into a fragment-based USD pipeline for Houdini Solaris, and the **only
source of truth** for it: the specs in `vault/`, the tools, and this file. Older material describing
"blocks", "assemblies" and "shot roots" (`Myreze_USD_Pipeline_Guide_V3` and the like) is the retired model.
Don't build on it.

Read first: `README.md` (what each folder is), `vault/Home.md` (every spec), `vault/Specs/Fragments.md`
(the model) and `vault/Vault conventions.md` (how the vault is written). Each tool's manual is its own
README: `workbench/README.md`, `render/README.md`, `blender/mz_fragment_export/README.md`, `houdini/src/*/README.md`.

## How we work

- **The vault moves with the work.** When we agree on a convention or change how a tool behaves, update the
  spec or tool page in the same change, as part of the job; no need to ask first. One home per fact: link,
  don't restate (see Vault conventions). Only a person sets `status: decided`.
- **Test projects are local and read-only to you.** The test project (currently `S:\2026\Alhambra`, with
  `fragment_types.json` at its top and content under `content/alhambra/`) belongs to the user, who rebuilds
  it from the tools. Read it, stage from it, never write to it. It is not in the repo.
- **The registry lives here.** `fragment_types.json` at the repo root is the source; a project holds a copy
  the user updates by hand.
- **You can't push.** Write files into the repo, then give the user PowerShell to commit and push (they push as
  `haavardhv`):
  ```powershell
  cd V:\Projects_Havard\2026\USD_RND\USD_Pipeline_FragmentBased
  git add <files>
  git commit -m "<what changed>"
  git push
  ```
  The clone has `core.longpaths=true` (ALab's reference paths are long).
- **Before writing a file into the repo**, check it hasn't changed on disk since you read it (the user edits
  too), and run the tests below when the workbench or `proxy.py` changed.
- **Principles that decide most questions** (each written in its spec): tools propose, the human decides. The
  fragment ROP exports what it is fed and never reshapes it; the Blender exporter may reshape, because
  Blender can't author the fragment layout itself. The workbench writes composition only, with one exception,
  a geo proxy. Kind and type belong to the entity, never to a fragment. Container roots are untyped from the
  start. Materials are assigned in Houdini. No `.rat` files.
- **The workbench shows state, not instructions.** Don't add hint lines, summaries, counts or legends to the window: what a
  control does goes in its tooltip, keys and colours in the F1 help (`HELP_KEYS` in `workbench.py`), the rest in its README.
  State is shown as compactly as it can be: an icon, a colour, a count on the one control it concerns. The look follows
  Cinema 4D 2026 (`theme.py`).

## Build, install, test

| What | How |
|---|---|
| Workbench | `workbench\setup.bat` (no viewport, `%LOCALAPPDATA%\EntityComposer\venv`) or `workbench\setup_viewport.bat` (with the Storm viewport, `...\viewenv`, OpenUSD 26.08 from conda-forge, Python 3.12). Either one registers the Explorer right-click entries. |
| Workbench tests | `"%LOCALAPPDATA%\EntityComposer\viewenv\python.exe" workbench\tests\run_tests.py S:\2026\Alhambra`, a little over a minute, offscreen. They copy the project's USD files to a temp folder first. In a cloud session: `pip install usd-core PySide6 numpy fast-simplification`, stage the project's `fragment_types.json` and `content/**/*.usd*`, and run against the staged copy. |
| Fragment ROP, texture ROP | Change `houdini/src/<hda>/`, then rebuild: `hython houdini/src/mz_fragment_rop/build_mz_fragment_rop.py`, or in Houdini's Python shell, one line: `exec(open(r"V:/.../houdini/src/mz_fragment_rop/build_mz_fragment_rop.py").read())`. The script saves the `.hdalc` into `houdini/`. |
| Render queue | `render\render_queue.bat` runs it in the workbench's environment. Tests: `"%LOCALAPPDATA%\EntityComposer\viewenv\python.exe" render\tests\run_tests.py [S:\2026\Alhambra]`, a few seconds, offscreen, with a fake husk and a fake usdrecord (real MP4s when ffmpeg is found); given a project, it also reads its shots, read-only. |
| Blender add-on | `python blender/build_mz_fragment_export.py` (Python 3.11+) writes `blender/dist/mz_fragment_export-<version>.zip`; install it in Blender from disk. |

`houdini/src/mz_fragment_rop/fragment_publish.py` is shared: the ROP, the Blender exporter and the
workbench's Create proxy all publish through it. Change it once and all three follow.

## Environment

Windows. Houdini 22 Indie (the Steam edition) with Karma XPU. Blender 5.3. Project data in SVN. GitHub:
`haavardhv/USD_Pipeline_FragmentBased`, branch `main`.

## Gotchas

- Houdini often writes data as a time sample at the start frame only, with no default value. Read values
  at `Usd.TimeCode.EarliestTime()`, never `Default()`, or bounds and extents come out empty.
- USD keeps an open layer in memory: rewriting its file doesn't change it. After writing a file a view may
  hold, `Reload` the layer, and read files you just wrote with `Sdf.Layer.OpenAsAnonymous` in tests.
- Windows won't delete a `.usdc` while a layer still has it open. Build in memory and write once.
- A stage freed mid-`Traverse()` expires its prims: keep the stage in a variable.

## Known limits

- Create proxy decimates native instances (instanceable prims) only in the one-mesh mode, which expands
  them; the keep-the-hierarchy mode leaves them as they are.
- The workbench's open question: how it presents a large project with many assets and several authors.
