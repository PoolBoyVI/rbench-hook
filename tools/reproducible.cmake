# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The rbench contributors
#
# Included after every project() call of the ScriptHook VI build (build_hook.cmd passes it as
# CMAKE_PROJECT_INCLUDE), so the unmodified upstream sources build the same bytes in any folder:
#   /Brepro                no time stamps in objects and images; the PDB id is a hash of the content
#   /PDBALTPATH:%_PDB%     the image names its PDB by file name only, not by the build folder
# The VIrage plugin's CMakeLists.txt (src/virage-plugin) sets the same two options itself.
include_guard(DIRECTORY)
add_compile_options($<$<COMPILE_LANGUAGE:C,CXX>:/Brepro>)
add_link_options(/Brepro /PDBALTPATH:%_PDB%)
