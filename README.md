<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# rbench-hook

The **hook pack** of rbench: the script-hook core, the flight plugin and the native table that
rbench stages into a runner's run folder for a benchmark, built here from pinned public source with
a pinned compiler, so that every byte can be traced to its source and rebuilt.

This repository is separate from rbench's on purpose: rbench bundles a released hook pack (checked
against the hashes in its `packaging/pins.json`) and never needs this repository at run time.

## What a hook pack is

A release `hook-pack-<n>` holds four assets:

| Asset | What it is |
|---|---|
| `hook-pack-<n>.zip` | the files below, plus `hook-pack.json` |
| `hook-pack-<n>-source.zip` | the corresponding source: every file of this repository at the release commit (the zip comment names it) |
| `SHA256SUMS.txt` | SHA-256 of the two zips and of `hook-pack.json` |
| `hook-pack.json` | the manifest, the same file as inside the pack zip |

Inside `hook-pack-<n>.zip`:

| File | Built from |
|---|---|
| `shvi_core.dll` | ScriptHook VI `bfb9a3e3` (ABI 1.10), unmodified, with MinHook `c3fcafdc` and Dear ImGui `c1aaac65` |
| `plugins/benchmark_flyover.asi` | VIrage's `benchmark_flyover` plugin at `53730c25` with the patches of `patches/` (it writes its output into `BENCHMARK_RUN_DIR`) |
| `natives/1794606036.json` | ScriptHook VI's crossmap plus the NativeDB entries named in `native_names.txt`: 81 entries, including all 39 natives the plugin calls |
| `hook-pack.json` | the manifest (below) |
| `NOTICE.md`, `LICENSES/` | the notices and licence texts of every part |

rbench copies `shvi_core.dll`, `natives\1794606036.json` and `plugins\benchmark_flyover.asi` into a
run's `shvi\` folder; rbench's own `xinput1_4.dll` proxy loads the core and calls `shvi_core_start`.

### `hook-pack.json` (schema `rbench-hookpack-1`)

```json
{"schema": "rbench-hookpack-1", "version": 2,
 "shvi": {"commit": "<40 hex>", "abi": "1.10", "source": "fork snapshot",
          "deps": {"minhook": "<40 hex>", "imgui": "<40 hex>", "zycore": "<40 hex>", "zydis": "<40 hex>"}},
 "plugin": {"project": "VIrage", "commit": "<40 hex>", "file": "plugins/benchmark_flyover.asi"},
 "natives": {"file": "natives/1794606036.json", "entries": 81, "required_present": 39},
 "toolchain": {"runner_image": "windows-2022 <image version>",
               "vc_component": "Microsoft.VisualStudio.Component.VC.14.44.17.14.x86.x64",
               "vcvars_ver": "14.44", "cl_version": "19.44.35230", "generator": "Visual Studio 17 2022",
               "flags": ["/Brepro", "/PDBALTPATH:%_PDB%"],
               "core_flags": ["/experimental:deterministic", "/pathmap:<repository>\\src=\\rbench-hook\\src"]},
 "files": {"<path in the zip>": {"sha256": "<64 hex>", "bytes": 0}},
 "source_zip": {"name": "hook-pack-2-source.zip", "sha256": "<64 hex>"}}
```

`files` lists every file of the pack zip except `hook-pack.json` itself (the licence texts and
`NOTICE.md` included). `toolchain.cl_version` is the compiler version CMake recorded for the build,
not a claim. `flags` are used by both builds, `core_flags` by the core build only (see Reproducibility).
A local build says `"runner_image": "local build (not windows-2022)"`.

## Layout

| Path | What |
|---|---|
| `src/scripthook-vi/` | ScriptHook VI at `bfb9a3e3`, every file byte for byte (git tree equal to upstream's) |
| `src/deps/{minhook,imgui,zycore,zydis}/` | the four dependencies at the commits ScriptHook VI's `CMakeLists.txt` pins (Zydis without its Zycore gitlink) |
| `src/virage-plugin/` | VIrage's three plugin source files and its `LICENSE` at `53730c25`, and `CMakeLists.txt`, the plugin-only project that uses the SDK's `sdk/cmake/ShviMod.cmake` |
| `patches/` | the changes to VIrage's plugin sources, one `.patch` file each: hook pack 2 has one (the camera turns without marking a cut) |
| `native_names.txt` | the natives the table adds to the crossmap (VIrage's list) |
| `toolchain.env` | the pinned toolchain |
| `build_hook.cmd`, `build_plugin.cmd` | build the core and the plugin |
| `tools/patch_plugin.py` | makes the patched plugin sources that `build_plugin.cmd` compiles |
| `tools/make_natives.py`, `tools/make_manifest.py` | make the native table; make, compare and verify the pack |
| `tools/msvc_env.cmd`, `tools/reproducible.cmake` | toolchain selection and the reproducibility flags |
| `tests/` | standard-library tests of the tools and of the repository |
| `.github/workflows/hookpack.yml` | CI and draft releases |

## Building it yourself

Prerequisites (Windows x64):
- Visual Studio 2022 or its Build Tools (17.14) with the MSVC v143 **14.44** toolset (component
  `Microsoft.VisualStudio.Component.VC.14.44.17.14.x86.x64`, or the default x64 tools of 17.14),
  the **Windows 11 SDK 10.0.26100** and the C++ CMake tools;
- Python 3.12 (standard library only) and git.

From any folder:

```
build_hook.cmd
build_plugin.cmd
python -I tools\make_natives.py
python -I tools\make_manifest.py build
```

Each script takes the repository from its own location. The two `.cmd` scripts take an optional
output folder (default `out\` in the repository) and delete their CMake build tree first; pass the
same folder to the Python tools with `--out`. The results are `out\hook-pack.json`,
`out\hook-pack-2.zip`, `out\hook-pack-2-source.zip`, `out\SHA256SUMS.txt` and the unpacked pack in
`out\pack\`. Nothing is downloaded: FetchContent is switched off and pointed at `src\deps\`.

`tools\msvc_env.cmd` finds Visual Studio with `vswhere`, runs `vcvarsall x64 10.0.26100.0
-vcvars_ver=14.44` and stops when `cl` is not 19.44.35230. `make_manifest.py build` then checks
what each CMake build tree really used (generator, `cl`, MSVC tools folder, Windows SDK, the two
flags), that both binaries are x64 DLLs with their entry points, that the table holds every native
the plugin calls, and that no file of the pack contains a path of the build machine; and it refuses
to make the source zip from a working tree with uncommitted changes (`--allow-dirty` for
experiments only).

Run the tests with `python -I tests\test_<name>.py` (each file alone) or
`python -I -m unittest discover -s tests`. Tests that need a local build or git skip with the
reason. `RBENCH_PRIVATE_DENYLIST=<file outside the repository>` adds private terms (one per line)
to the publishability check of `tests\test_repository.py`.

## Reproducibility

- Both builds add `/Brepro` (no time stamps; the PDB id is a hash of the content) and
  `/PDBALTPATH:%_PDB%` (the image names its PDB without a folder) to upstream's own flags:
  `tools\reproducible.cmake` for the core, `src\virage-plugin\CMakeLists.txt` for the plugin.
- MSVC names every anonymous namespace `?A0x<hash>` with a hash of the source file's absolute
  path, and the core's RTTI carries such names into `shvi_core.dll`. So the core build
  also uses `/experimental:deterministic` with `/pathmap:<repository>\src=\rbench-hook\src`, which
  hash the mapped path instead: the folder of the checkout and its line endings no longer change the
  DLL. (Only `src\` is mapped: the option also maps the compiler's own PDB output path, which must
  stay real.) The plugin has
  no such names in its image and keeps the recipe of its known hash. The sources use no `__DATE__`
  or `__TIME__`. So the same compiler and SDK give the same bytes in any folder; CI builds every
  commit twice in two folders and compares (`make_manifest.py compare`).
- CMake escapes the `%` of `%_PDB%` once more for MSBuild, so the CodeView record names the PDB
  `%%%shvi_core.pdb%%%` and `%%%benchmark_flyover.pdb%%%`: no path, harmless, and kept because the
  known plugin hash was built that way.
- Builds by another compiler differ (even by a different patch of the same MSVC), so the pins are
  the hashes of the first green CI build with the pinned toolset, not anyone else's build. One
  cross-check is known: with `cl` 19.44.35230 the patched plugin of hook pack 2 is 300,544 bytes with SHA-256
  `41a31f05d806417d13a30517d28f5de2be793663e48b36428e459bed3ada4669`, and `make_manifest.py build`
  refuses any other plugin from that compiler.
- The pack zip is stored (not compressed), with fixed dates, sorted names and fixed attributes, so
  its bytes depend only on its files. The source zip is deflated with Python's zlib: rebuilt with
  the same Python minor version (CI uses 3.12) it is byte-identical; with another zlib only its
  compressed bytes differ, never the files in it.
- `.gitattributes` turns off line-ending conversion for this repository's own files. The upstream
  snapshots keep their own `.gitattributes` (git applies them inside their folders), so a checkout
  may give their text files CRLF line ends; the blobs are upstream's, and the binaries do not
  depend on the line ends (a build from the LF source zip gives the same hashes). The tests compare
  some of those files byte for byte, so on Windows clone with
  `git -c core.autocrlf=false -c core.eol=lf clone <url>` (CI sets both before its checkouts).

## Checking a pack

```
python -I tools\make_manifest.py verify hook-pack-2.zip --manifest hook-pack.json
```

checks every file of the zip against its `hook-pack.json` (and that this equals the release's),
and lists unlisted or missing files. Check the zips themselves against `SHA256SUMS.txt`.

## CI and releases

`.github/workflows/hookpack.yml` runs on `windows-2022` for every push and pull request:
1. installs the pinned VC component and SDK with the Visual Studio installer, selects them with
   `vcvarsall x64 <sdk> -vcvars_ver=14.44`, prints `cl` and fails unless it is the version of
   `toolchain.env`;
2. runs the tests with Python 3.12;
3. builds the pack in two checkouts in different folders, offline, and fails unless both are
   identical;
4. uploads the outputs as an artifact.

A tag `hook-pack-<n>` (it must match `HOOK_PACK_VERSION` in `tools/make_manifest.py`) also creates a
**draft** release with the four assets; a maintainer reads the build log (two identical builds,
toolchain check, cross-check) and publishes it. A manual run of the workflow on `main` with
`draft_release` ticked makes the same draft without a tag: GitHub creates the tag `hook-pack-<n>` at
the built commit when the draft is published. The hashes of that first green build are the pins:
rbench's `packaging/pins.json` takes `hook_pack` (zip SHA-256, `files`, `toolchain`) from the
released `hook-pack.json`, and a later build of the same tag must give the same hashes.

## Changing the pack

Any change to `src/`, `patches/`, `native_names.txt`, `toolchain.env` or the build scripts makes a
new hook pack: raise `HOOK_PACK_VERSION`, update the tree ids in `tools/make_manifest.py` when a
snapshot changes (`tests/test_sources.py` checks them), build, tag `hook-pack-<n>`, and let rbench
pin the new release after the live checks. A snapshot is replaced by writing the blobs of the new
upstream commit with their exact bytes and modes (no `git archive` with line-ending conversion) and
checking that the folder's git tree equals upstream's.

## Licence

This repository's own files: GPL-3.0-or-later (`LICENSES/GPL-3.0-or-later.txt`). The snapshots keep
their licences; see `NOTICE.md`.
