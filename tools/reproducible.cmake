# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The rbench contributors
#
# Included after every project() call of the ScriptHook VI build (build_hook.cmd passes it as
# CMAKE_PROJECT_INCLUDE), so the unmodified upstream sources build the same bytes in any folder:
#   /Brepro                     no time stamps in objects and images; the PDB id is a hash of the content
#   /PDBALTPATH:%_PDB%          the image names its PDB by file name only, not by the build folder
#   /experimental:deterministic with /pathmap: MSVC names each anonymous namespace ?A0x<hash> by a hash
#                               of the source file's absolute path, and those names reach the DLL in RTTI
#                               type names; with these options it hashes the mapped path instead
#                               (\rbench-hook\src\...), so the folder of the checkout and its line endings
#                               do not change the DLL. Only src\ is mapped: /pathmap also maps the compiler's
#                               own output paths (the /Fd PDB), which must stay real, and the build folder
#                               holds no compiled source.
# The VIrage plugin's CMakeLists.txt (src/virage-plugin) sets /Brepro and /PDBALTPATH itself; it has no
# anonymous-namespace type names in its image, and its known hash was built without the last two options.
include_guard(DIRECTORY)
add_compile_options($<$<COMPILE_LANGUAGE:C,CXX>:/Brepro>)
add_link_options(/Brepro /PDBALTPATH:%_PDB%)

get_filename_component(_hookpack_src "${CMAKE_CURRENT_LIST_DIR}/../src" ABSOLUTE)
file(TO_NATIVE_PATH "${_hookpack_src}" _hookpack_src)
add_compile_options(
  $<$<COMPILE_LANGUAGE:C,CXX>:/experimental:deterministic>
  "$<$<COMPILE_LANGUAGE:C,CXX>:/pathmap:${_hookpack_src}=\\rbench-hook\\src>")
