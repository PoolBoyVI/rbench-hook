<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# patches

Empty on purpose: hook pack 1 builds the snapshots under `src/` unmodified.

A later hook pack that needs a change to upstream code (for example a guard for plugin ticks, should
the live checks show stalls) adds it here as a `.patch` file, together with the build support that
applies it and a new hook pack number. Until then `build_hook.cmd` and `build_plugin.cmd` refuse to
build when this folder holds a `.patch` file, so a patch can never be skipped silently.
