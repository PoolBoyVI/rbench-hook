# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The rbench contributors
#
# Plugin-only build of VIrage's benchmark_flyover.asi (53730c25, MIT, the three source files in
# this folder) against the ScriptHook VI SDK of src/scripthook-vi (bfb9a3e3), through the SDK's
# own sdk/cmake/ShviMod.cmake. Only this file is rbench-hook's; the sources are VIrage's.
# PLUGIN_SOURCES names the folder with the patched copies (tools/patch_plugin.py). The compile options are those ScriptHook VI's top-level CMakeLists.txt gives every
# target, plus /Brepro and /PDBALTPATH:%_PDB% so that the same compiler gives the same bytes in
# any folder. Built by build_plugin.cmd with the "Visual Studio 17 2022" generator (the Ninja
# generator gives other code).
cmake_minimum_required(VERSION 3.24)
project(virage_flyover LANGUAGES C CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
set(SHVI_BUILD_SIM OFF CACHE BOOL "" FORCE)
include("${CMAKE_CURRENT_LIST_DIR}/../scripthook-vi/sdk/cmake/ShviMod.cmake")
# The same options as ScriptHook VI's own CMakeLists.txt (bfb9a3e3) gives every target.
add_compile_definitions(WIN32_LEAN_AND_MEAN NOMINMAX UNICODE _UNICODE _CRT_SECURE_NO_WARNINGS)
add_compile_options($<$<COMPILE_LANGUAGE:C,CXX>:/W4> $<$<COMPILE_LANGUAGE:CXX>:/permissive-> $<$<COMPILE_LANGUAGE:C,CXX>:/utf-8>)
add_compile_options($<$<AND:$<CONFIG:Release>,$<COMPILE_LANGUAGE:C,CXX>>:/Zi>)
add_compile_options(/Brepro)
add_link_options(/Brepro /PDBALTPATH:%_PDB%)
if(NOT PLUGIN_SOURCES)
  message(FATAL_ERROR "PLUGIN_SOURCES is not set: build with build_plugin.cmd, which applies patches/ first")
endif()
shvi_add_mod(benchmark_flyover SOURCES "${PLUGIN_SOURCES}/benchmark_flyover.cpp" NO_INSTALL)
