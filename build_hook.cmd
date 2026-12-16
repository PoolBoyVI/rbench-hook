@echo off
rem SPDX-License-Identifier: GPL-3.0-or-later
rem Copyright (C) 2026 The rbench contributors
rem
rem build_hook.cmd [out folder]
rem
rem Builds shvi_core.dll from the unmodified ScriptHook VI snapshot (src\scripthook-vi) and the
rem pinned dependencies (src\deps), offline: FetchContent never reaches the network.
rem   toolchain   the pins of toolchain.env (tools\msvc_env.cmd fails on any other cl)
rem   flags       upstream's own, plus /Brepro, /PDBALTPATH:%%_PDB%%, /experimental:deterministic
rem               and /pathmap for src\ (tools\reproducible.cmake)
rem   build tree  <out>\build\hook       (deleted first, so every build is a clean one)
rem   output      <out>\pack\shvi_core.dll
rem <out> defaults to the folder "out" next to this script. Works from any current directory.
rem Exit code 0 on success, 1 on any failure.
setlocal EnableExtensions

set "ROOT=%~dp0."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
set "OUT=%ROOT%\out"
if not "%~1"=="" set "OUT=%~f1"
set "BUILD=%OUT%\build\hook"
set "PACK=%OUT%\pack"

rem Hook pack 1 builds the snapshots unmodified; a patch needs build support added with it.
if exist "%ROOT%\patches\*.patch" goto patches

call "%ROOT%\tools\msvc_env.cmd"
if errorlevel 1 exit /b 1

set "SRC=%ROOT:\=/%/src"
if exist "%BUILD%" rmdir /s /q "%BUILD%"
if exist "%BUILD%" goto failed
if not exist "%OUT%\build" mkdir "%OUT%\build"
if not exist "%PACK%" mkdir "%PACK%"

echo build_hook: configure (offline) in %BUILD%
"%HOOKPACK_CMAKE%" -S "%SRC%/scripthook-vi" -B "%BUILD%" -G "%HOOKPACK_GENERATOR%" -A x64 ^
    -DCMAKE_SYSTEM_VERSION=%HOOKPACK_WINDOWS_SDK% ^
    -DCMAKE_PROJECT_INCLUDE="%ROOT:\=/%/tools/reproducible.cmake" ^
    -DFETCHCONTENT_FULLY_DISCONNECTED=ON ^
    -DFETCHCONTENT_SOURCE_DIR_MINHOOK="%SRC%/deps/minhook" ^
    -DFETCHCONTENT_SOURCE_DIR_IMGUI="%SRC%/deps/imgui" ^
    -DFETCHCONTENT_SOURCE_DIR_ZYCORE="%SRC%/deps/zycore" ^
    -DFETCHCONTENT_SOURCE_DIR_ZYDIS="%SRC%/deps/zydis" > "%OUT%\build\hook-configure.log" 2>&1
if errorlevel 1 goto configure_failed

echo build_hook: build shvi_core (Release)
"%HOOKPACK_CMAKE%" --build "%BUILD%" --config Release --parallel 4 --target shvi_core -- /nologo /verbosity:minimal /nodeReuse:false > "%OUT%\build\hook-build.log" 2>&1
if errorlevel 1 goto build_failed
if not exist "%BUILD%\Release\shvi_core.dll" goto build_failed

copy /y "%BUILD%\Release\shvi_core.dll" "%PACK%\shvi_core.dll" >nul
if errorlevel 1 goto failed
echo build_hook: %PACK%\shvi_core.dll
exit /b 0

:patches
echo build_hook: patches\ holds .patch files, but this build applies none; hook pack 1 is unmodified upstream source 1>&2
exit /b 1
:configure_failed
echo build_hook: configure failed, see %OUT%\build\hook-configure.log 1>&2
exit /b 1
:build_failed
echo build_hook: build failed, see %OUT%\build\hook-build.log 1>&2
exit /b 1
:failed
echo build_hook: failed 1>&2
exit /b 1
