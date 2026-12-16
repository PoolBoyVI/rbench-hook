@echo off
rem SPDX-License-Identifier: GPL-3.0-or-later
rem Copyright (C) 2026 The rbench contributors
rem
rem Sets up the pinned MSVC toolchain of toolchain.env for build_hook.cmd and build_plugin.cmd:
rem   1. reads the pins (HOOKPACK_VC_COMPONENT, _VCVARS_VER, _CL_VERSION, _WINDOWS_SDK, _GENERATOR);
rem   2. finds Visual Studio 2022 with vswhere (no fixed install path);
rem   3. calls vcvarsall x64 <sdk> -vcvars_ver=<VCVARS_VER>;
rem   4. prints the cl banner and fails when cl is not CL_VERSION;
rem   5. sets HOOKPACK_CMAKE (the CMake that comes with Visual Studio, else the one on PATH).
rem Also sets MSBUILDDISABLENODEREUSE=1, so no MSBuild node stays behind after a build.
rem Call it with "call"; it changes the caller's environment. Exit code 0 when the toolchain
rem is the pinned one, 1 otherwise.

set "HOOKPACK_ROOT=%~dp0.."
for %%I in ("%HOOKPACK_ROOT%") do set "HOOKPACK_ROOT=%%~fI"
set "HOOKPACK_PINS=%HOOKPACK_ROOT%\toolchain.env"
if not exist "%HOOKPACK_PINS%" goto no_pins
for /f "usebackq eol=# tokens=1,* delims==" %%A in ("%HOOKPACK_PINS%") do set "HOOKPACK_%%A=%%B"
if not defined HOOKPACK_CL_VERSION goto no_pins
if not defined HOOKPACK_VCVARS_VER goto no_pins
if not defined HOOKPACK_WINDOWS_SDK goto no_pins

set "HOOKPACK_VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%HOOKPACK_VSWHERE%" goto no_vs
set "HOOKPACK_VS="
for /f "usebackq delims=" %%P in (`"%HOOKPACK_VSWHERE%" -latest -products * -version [17.0^,18.0^) -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "HOOKPACK_VS=%%P"
if not defined HOOKPACK_VS goto no_vs
if not exist "%HOOKPACK_VS%\VC\Auxiliary\Build\vcvarsall.bat" goto no_vs

rem No MSBuild worker node may outlive a build (CMake's compiler checks run MSBuild too).
set "MSBUILDDISABLENODEREUSE=1"
rem vcvarsall looks for vswhere on PATH as well.
set "PATH=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer;%PATH%"
call "%HOOKPACK_VS%\VC\Auxiliary\Build\vcvarsall.bat" x64 %HOOKPACK_WINDOWS_SDK% -vcvars_ver=%HOOKPACK_VCVARS_VER% >nul
if errorlevel 1 goto no_toolset
if not defined VCToolsVersion goto no_toolset
if not "%WindowsSDKVersion%"=="%HOOKPACK_WINDOWS_SDK%\" goto no_sdk

echo toolchain: Visual Studio %VSCMD_VER%, MSVC tools %VCToolsVersion%, Windows SDK %HOOKPACK_WINDOWS_SDK%
cl 2>&1 | findstr /b /c:"Microsoft (R)"
cl 2>&1 | findstr /c:" %HOOKPACK_CL_VERSION% " >nul
if errorlevel 1 goto wrong_cl

set "HOOKPACK_CMAKE=%HOOKPACK_VS%\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe"
if exist "%HOOKPACK_CMAKE%" goto cmake_found
set "HOOKPACK_CMAKE="
for /f "delims=" %%C in ('where cmake 2^>nul') do if not defined HOOKPACK_CMAKE set "HOOKPACK_CMAKE=%%C"
if not defined HOOKPACK_CMAKE goto no_cmake
:cmake_found
set "HOOKPACK_CMAKE_VERSION="
for /f "delims=" %%V in ('call "%HOOKPACK_CMAKE%" --version') do if not defined HOOKPACK_CMAKE_VERSION set "HOOKPACK_CMAKE_VERSION=%%V"
echo toolchain: %HOOKPACK_CMAKE_VERSION%
exit /b 0

:no_pins
echo msvc_env: toolchain.env is missing or incomplete 1>&2
exit /b 1
:no_vs
echo msvc_env: Visual Studio 2022 with the C++ x64 tools was not found (vswhere) 1>&2
exit /b 1
:no_toolset
echo msvc_env: vcvarsall could not select MSVC %HOOKPACK_VCVARS_VER% with Windows SDK %HOOKPACK_WINDOWS_SDK%; install %HOOKPACK_VC_COMPONENT% and the SDK 1>&2
exit /b 1
:no_sdk
echo msvc_env: Windows SDK %HOOKPACK_WINDOWS_SDK% is not installed (vcvarsall chose "%WindowsSDKVersion%") 1>&2
exit /b 1
:wrong_cl
echo msvc_env: cl is not the pinned version %HOOKPACK_CL_VERSION% (toolchain.env); refusing to build 1>&2
exit /b 1
:no_cmake
echo msvc_env: CMake was not found (Visual Studio's CMake component or cmake on PATH) 1>&2
exit /b 1
