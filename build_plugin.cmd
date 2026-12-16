@echo off
rem SPDX-License-Identifier: GPL-3.0-or-later
rem Copyright (C) 2026 The rbench contributors
rem
rem build_plugin.cmd [out folder]
rem
rem Builds benchmark_flyover.asi from VIrage's plugin sources (src\virage-plugin, 53730c25,
rem unmodified) against the ScriptHook VI SDK (src\scripthook-vi), through the plugin-only project
rem src\virage-plugin\CMakeLists.txt. No network, no ScriptHook VI core build.
rem   toolchain   the pins of toolchain.env (tools\msvc_env.cmd fails on any other cl)
rem   build tree  <out>\build\plugin     (deleted first, so every build is a clean one)
rem   output      <out>\pack\plugins\benchmark_flyover.asi
rem <out> defaults to the folder "out" next to this script. Works from any current directory.
rem Exit code 0 on success, 1 on any failure.
setlocal EnableExtensions

set "ROOT=%~dp0."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
set "OUT=%ROOT%\out"
if not "%~1"=="" set "OUT=%~f1"
set "BUILD=%OUT%\build\plugin"
set "PACK=%OUT%\pack"

if exist "%ROOT%\patches\*.patch" goto patches

call "%ROOT%\tools\msvc_env.cmd"
if errorlevel 1 exit /b 1

if exist "%BUILD%" rmdir /s /q "%BUILD%"
if exist "%BUILD%" goto failed
if not exist "%OUT%\build" mkdir "%OUT%\build"
if not exist "%PACK%\plugins" mkdir "%PACK%\plugins"

echo build_plugin: configure in %BUILD%
"%HOOKPACK_CMAKE%" -S "%ROOT:\=/%/src/virage-plugin" -B "%BUILD%" -G "%HOOKPACK_GENERATOR%" -A x64 ^
    -DCMAKE_SYSTEM_VERSION=%HOOKPACK_WINDOWS_SDK% > "%OUT%\build\plugin-configure.log" 2>&1
if errorlevel 1 goto configure_failed

echo build_plugin: build benchmark_flyover (Release)
"%HOOKPACK_CMAKE%" --build "%BUILD%" --config Release --target benchmark_flyover -- /nologo /verbosity:minimal /nodeReuse:false > "%OUT%\build\plugin-build.log" 2>&1
if errorlevel 1 goto build_failed
if not exist "%BUILD%\shvi\plugins\benchmark_flyover.asi" goto build_failed

copy /y "%BUILD%\shvi\plugins\benchmark_flyover.asi" "%PACK%\plugins\benchmark_flyover.asi" >nul
if errorlevel 1 goto failed
echo build_plugin: %PACK%\plugins\benchmark_flyover.asi
exit /b 0

:patches
echo build_plugin: patches\ holds .patch files, but this build applies none; hook pack 1 is unmodified upstream source 1>&2
exit /b 1
:configure_failed
echo build_plugin: configure failed, see %OUT%\build\plugin-configure.log 1>&2
exit /b 1
:build_failed
echo build_plugin: build failed, see %OUT%\build\plugin-build.log 1>&2
exit /b 1
:failed
echo build_plugin: failed 1>&2
exit /b 1
