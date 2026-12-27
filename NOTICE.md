<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Notices of the rbench hook pack

The hook pack is the script-hook core, the flight plugin and the native table that rbench stages
into a runner's run folder for a benchmark. This repository holds their complete source and the
scripts that build them; each release holds `hook-pack-<n>.zip` (the files) and
`hook-pack-<n>-source.zip` (the corresponding source of exactly that build: every file of this
repository at the release commit).

No warranty: the hook pack is distributed in the hope that it will be useful, but without any
warranty; without even the implied warranty of merchantability or fitness for a particular purpose.

The hook pack is not affiliated with, endorsed by or connected to the game's publisher, the
authors of ScriptHook VI or VIrage, or the authors of any runner. It contains no game files and no
game data; you need your own copy of the game.

## What the pack contains

| File in the pack | Made from | Licence |
|---|---|---|
| `shvi_core.dll` | ScriptHook VI at `bfb9a3e3b48bc6299fcce8296d1768f9ef941de9` (ABI 1.10), **unmodified**, built with MinHook and Dear ImGui (statically linked) | GPL-3.0-or-later; MinHook BSD-2-Clause; Dear ImGui MIT |
| `plugins/benchmark_flyover.asi` | VIrage's `benchmark_flyover` plugin at `53730c25f7a895fe4cdf76bc2b76a7814ff3f3a5`, **modified** (the patches of `patches/`: its camera turns without marking a cut), built against the ScriptHook VI SDK headers above | MIT (VIrage); SDK headers GPL-3.0-or-later |
| `natives/1794606036.json` | ScriptHook VI's NativeDB data, adapted (below) | CC BY 4.0 |
| `hook-pack.json`, `NOTICE.md` | this repository | GPL-3.0-or-later |
| `LICENSES/` | the licence texts named here | each text's own terms |

Both binaries are linked with the static Microsoft C/C++ runtime of the pinned MSVC toolset
(`toolchain.env`).

## Components

1. **ScriptHook VI** (`src/scripthook-vi`). Copyright (C) 2026 the ScriptHook VI contributors.
   GNU General Public License, version 3 or (at your option) any later version:
   `LICENSES/GPL-3.0-or-later.txt`. The original repository (`github.com/modpapi/scripthook-vi`) is
   no longer available; the snapshot was taken from a public fork that keeps its history, and its
   git tree is identical to upstream's tree of commit `bfb9a3e3` (tree
   `89cb93f8826c8e1f8174d07119aa86ec30f19ea9`).
2. **NativeDB data** (`src/scripthook-vi/nativedb/db/`). Copyright (C) 2026 the ScriptHook VI
   contributors. Creative Commons Attribution 4.0 International: `LICENSES/CC-BY-4.0.txt`,
   <https://creativecommons.org/licenses/by/4.0/>. `natives/1794606036.json` is **adapted** from it:
   ScriptHook VI's crossmap `crossmap/gta6_xbox_1.0.2.1.json` plus the entries of
   `nativedb/db/1794606036/native_table_full.json` named in `native_names.txt` (a subset of 81
   entries), written again as JSON by `tools/make_natives.py`; no entry's values were changed. The
   licence covers only the rights the ScriptHook VI contributors hold in that database.
3. **MinHook** v1.3.4 (`src/deps/minhook`, `c3fcafdc10146beb5919319d0683e44e3c30d537`,
   from `github.com/TsudaKageyu/minhook`). Copyright (C) 2009-2017 Tsuda Kageyu; portions
   Copyright (c) 2008-2009 Vyacheslav Patkov. BSD 2-Clause: `LICENSES/MinHook-BSD-2-Clause.txt`.
4. **Dear ImGui** v1.93.0 (`src/deps/imgui`, `c1aaac65e896a45f81f47a4d68f9959e0f86c859`, from
   `github.com/ocornut/imgui`). Copyright (c) 2014-2026 Omar Cornut. MIT: `LICENSES/DearImGui-MIT.txt`.
5. **Zycore** v1.5.2 (`src/deps/zycore`, `0b2432ced0884fd152b471d97ecf0258ff4d859f`) and **Zydis**
   v4.1.1 (`src/deps/zydis`, `a2278f1d254e492f6a6b39f6cb5d1f5d515659dc`), from
   `github.com/zyantific`. Copyright (c) 2018-2024 and 2014-2024 Florian Bernd. MIT:
   `LICENSES/Zycore-MIT.txt`, `LICENSES/Zydis-MIT.txt`. ScriptHook VI's build configures them for its
   NativeDB tools; they are not linked into `shvi_core.dll` and are part of the source only.
6. **VIrage** `benchmark_flyover` plugin (`src/virage-plugin`, from `github.com/VIrage-bench/VIrage`,
   `plugins/benchmark_flyover.cpp`, `plugins/benchmark_scene.hpp`, `plugins/benchmark_route.hpp`
   and `LICENSE` at `53730c25`). Copyright (c) 2026 The VIrage Team. MIT: `LICENSES/VIrage-MIT.txt`.
7. **rbench-hook** itself (the build scripts, `tools/`, `tests/`, the workflow, `native_names.txt`,
   `src/virage-plugin/CMakeLists.txt` and these notices). Copyright (C) 2026 The rbench
   contributors. GPL-3.0-or-later: `LICENSES/GPL-3.0-or-later.txt`.

## Corresponding source

The corresponding source of a hook pack is `hook-pack-<n>-source.zip` in the same release: every
file of this repository at the commit the release was built from (its zip comment names the
commit), including the build scripts, `toolchain.env` and the workflow that built it. The snapshots
under `src/` are upstream's files byte for byte; `patches/` holds the changes made to
VIrage's plugin, which the build applies to a copy of its sources.
