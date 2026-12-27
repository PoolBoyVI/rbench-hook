<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# patches

Changes to VIrage's plugin sources (`src/virage-plugin/`), one `.patch` file each. The snapshot stays
upstream's, byte for byte; `build_plugin.cmd` compiles a copy to which `tools/patch_plugin.py` has applied every
patch in the order of the names. A patch has to fit exactly, or the build stops.

| Patch | Since | Why |
|---|---|---|
| `0001-turn-the-flight-camera-without-a-cut.patch` | hook pack 2 | the plugin marked every turn of its camera as a cut, which made the game drop its lighting history: grain and moving patches indoors |

Only the plugin can be patched: a patch of another folder is refused. A change to ScriptHook VI's core needs its own
build support. Every new or changed patch makes a new hook pack number.
