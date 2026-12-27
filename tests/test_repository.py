# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The rbench contributors
"""Tests of this repository's own files: SPDX headers, publishability rules (no machine path, user
folder, e-mail, unexplained 64-hex value), the build scripts, the workflow and the pins.
RBENCH_PRIVATE_DENYLIST=<file outside the repository> adds private terms (one per line) that no own
file and no file of a local build in out/ may contain.
Run alone: python -I tests/test_repository.py"""

import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import make_manifest as mm  # noqa: E402

THIRD_PARTY = ("src/scripthook-vi/", "src/deps/", "LICENSES/", "out/", ".git/")
THIRD_PARTY_FILES = tuple("src/virage-plugin/" + name for name in mm.PLUGIN_SOURCE["blobs"])
SPDX = "SPDX-License-Identifier: GPL-3.0-or-later"
# Every 64-hex value in an own file, and why it is there.
ALLOWED_SHA256 = {
    "41a31f05d806417d13a30517d28f5de2be793663e48b36428e459bed3ada4669": "plugin cross-check hash with cl 19.44.35230 (hook pack 2)",
    "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986": "SHA-256 of the FSF's GPL-3.0 text",
    "b1895b09fc39b1d81edccec579a0bdcc4c33bbd906b65d4089232ad80614f5c2": "SHA-256 of the native table made from src/",
}
# Drive-letter paths an own file may hold: Windows' own folder and constructed test examples.
NEUTRAL_DRIVE_PATHS = ("c:\\windows\\", "d:\\a\\", "e:/a/")
ALLOWED_EMAIL_DOMAINS = ("users.noreply.github.com", "example.invalid", "example.org")
DRIVE_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:[\\/]")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
HEX64_RE = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{64}(?![0-9a-fA-F])")
ADDRESS_RE = re.compile(r"0x18[0-9a-fA-F]{7}\b")
ANALYSIS_WORD = "dis" + "assembl"


def own_files():
    """Repository-relative paths of rbench-hook's own files (the snapshots and licence texts left out)."""
    found = []
    for folder, dirs, names in os.walk(ROOT):
        relative_folder = os.path.relpath(folder, ROOT).replace(os.sep, "/")
        relative_folder = "" if relative_folder == "." else relative_folder + "/"
        dirs[:] = [name for name in dirs if not (relative_folder + name + "/").startswith(THIRD_PARTY)
                   and name != "__pycache__"]
        for name in names:
            relative = relative_folder + name
            if relative.startswith(THIRD_PARTY) or relative in THIRD_PARTY_FILES:
                continue
            found.append(relative)
    return sorted(found)


def text_of(relative):
    with open(os.path.join(ROOT, *relative.split("/")), "rb") as handle:
        return handle.read().decode("utf-8")


class Headers(unittest.TestCase):
    def test_own_files_are_the_expected_set(self):
        files = own_files()
        for name in ("README.md", "NOTICE.md", "toolchain.env", "native_names.txt", "build_hook.cmd",
                     "build_plugin.cmd", ".gitattributes", ".gitignore", "patches/README.md",
                     "src/virage-plugin/CMakeLists.txt", "tools/make_natives.py", "tools/make_manifest.py",
                     "tools/msvc_env.cmd", "tools/reproducible.cmake", ".github/workflows/hookpack.yml"):
            self.assertIn(name, files)

    def test_every_own_file_has_the_spdx_header(self):
        for relative in own_files():
            head = "\n".join(text_of(relative).splitlines()[:4])
            with self.subTest(file=relative):
                self.assertIn(SPDX, head)


class Publishable(unittest.TestCase):
    def test_no_machine_path_user_folder_or_email(self):
        for relative in own_files():
            text = text_of(relative).replace("\\\\", "\\")  # a backslash escaped in source code counts as one
            low = text.lower()
            with self.subTest(file=relative):
                for match in DRIVE_RE.finditer(low):
                    self.assertTrue(low[match.start():].startswith(NEUTRAL_DRIVE_PATHS),
                                    "drive path %r" % text[match.start():match.start() + 40])
                for match in re.finditer(r"[\\/]users[\\/]+([^\\/\s\"']*)", low):
                    self.assertIn(match.group(1), ("", "x", "<name>"), "user folder %r" % match.group(0))
                for match in EMAIL_RE.finditer(text):
                    self.assertTrue(match.group(1).lower().endswith(ALLOWED_EMAIL_DOMAINS), match.group(0))

    def test_every_64_hex_value_is_explained(self):
        for relative in own_files():
            for value in HEX64_RE.findall(text_of(relative)):
                with self.subTest(file=relative, value=value[:12]):
                    self.assertIn(value.lower(), ALLOWED_SHA256)

    def test_no_addresses_or_analysis_notes(self):
        for relative in own_files():
            text = text_of(relative)
            with self.subTest(file=relative):
                self.assertIsNone(ADDRESS_RE.search(text))
                self.assertNotIn(ANALYSIS_WORD, text.lower())

    @unittest.skipUnless(os.environ.get("RBENCH_PRIVATE_DENYLIST"), "RBENCH_PRIVATE_DENYLIST is not set")
    def test_private_deny_list(self):
        with open(os.environ["RBENCH_PRIVATE_DENYLIST"], encoding="utf-8") as handle:
            terms = [line.strip() for line in handle if line.strip() and not line.startswith("#")]
        self.assertTrue(terms)
        texts = {relative: text_of(relative) for relative in own_files()}
        pack = os.path.join(ROOT, "out", "pack")
        for folder, _, names in os.walk(pack):
            for name in names:
                path = os.path.join(folder, name)
                with open(path, "rb") as handle:
                    data = handle.read()
                texts["out/pack/" + os.path.relpath(path, pack).replace(os.sep, "/")] = "\n".join(mm._strings(data))
        for relative, text in sorted(texts.items()):
            low = text.lower()
            for term in terms:
                with self.subTest(file=relative):
                    self.assertNotIn(term.lower(), low, "a private term")


class Scripts(unittest.TestCase):
    def test_cmd_files_use_crlf_only_and_no_fixed_paths(self):
        for relative in ("build_hook.cmd", "build_plugin.cmd", "tools/msvc_env.cmd"):
            with open(os.path.join(ROOT, *relative.split("/")), "rb") as handle:
                data = handle.read()
            with self.subTest(file=relative):
                self.assertEqual(data.count(b"\n"), data.count(b"\r\n"))
                self.assertIsNone(DRIVE_RE.search(data.decode("ascii")))
                self.assertTrue(data.startswith(b"@echo off\r\n"))

    def test_build_scripts_use_the_pinned_toolchain_offline(self):
        hook = text_of("build_hook.cmd")
        plugin = text_of("build_plugin.cmd")
        for text in (hook, plugin):
            self.assertIn('call "%ROOT%\\tools\\msvc_env.cmd"', text)
            self.assertIn('-G "%HOOKPACK_GENERATOR%" -A x64', text)
            self.assertIn("-DCMAKE_SYSTEM_VERSION=%HOOKPACK_WINDOWS_SDK%", text)
            self.assertIn("/nodeReuse:false", text)  # no MSBuild node outlives the build
        self.assertIn("-DFETCHCONTENT_FULLY_DISCONNECTED=ON", hook)
        for name in ("MINHOOK", "IMGUI", "ZYCORE", "ZYDIS"):
            self.assertIn("-DFETCHCONTENT_SOURCE_DIR_%s=" % name, hook)
        self.assertIn('-DCMAKE_PROJECT_INCLUDE="%ROOT:\\=/%/tools/reproducible.cmake"', hook)
        self.assertIn("--target shvi_core", hook)
        self.assertIn("--target benchmark_flyover", plugin)
        self.assertIn('python -I "%ROOT%\\tools\\patch_plugin.py" "%PATCHED%"', plugin)
        self.assertIn('-DPLUGIN_SOURCES="%PATCHED:\\=/%"', plugin)
        env = text_of("tools/msvc_env.cmd")
        self.assertIn("vswhere.exe", env)
        self.assertIn("-vcvars_ver=%HOOKPACK_VCVARS_VER%", env)
        self.assertIn('findstr /c:" %HOOKPACK_CL_VERSION% "', env)
        self.assertIn('set "MSBUILDDISABLENODEREUSE=1"', env)
        cmake = text_of("tools/reproducible.cmake")
        self.assertIn("add_compile_options($<$<COMPILE_LANGUAGE:C,CXX>:/Brepro>)", cmake)
        self.assertIn("add_link_options(/Brepro /PDBALTPATH:%_PDB%)", cmake)
        self.assertIn("$<$<COMPILE_LANGUAGE:C,CXX>:/experimental:deterministic>", cmake)
        self.assertIn("/pathmap:${_hookpack_src}=\\\\rbench-hook\\\\src>", cmake)

    def test_every_patch_is_described(self):
        names = sorted(os.listdir(os.path.join(ROOT, "patches")))
        self.assertEqual(names, ["0001-turn-the-flight-camera-without-a-cut.patch", "README.md"])
        for name in names[:-1]:
            self.assertIn("`%s`" % name, text_of("patches/README.md"))

    def test_line_endings_are_not_converted(self):
        self.assertIn("* -text", text_of(".gitattributes").splitlines())
        self.assertIn("/out/", text_of(".gitignore").splitlines())

    def test_pins_are_consistent(self):
        pins = mm.read_pins(os.path.join(ROOT, "toolchain.env"))
        self.assertIn(".VC.%s." % pins["VCVARS_VER"], pins["VC_COMPONENT"])
        self.assertTrue(pins["CL_VERSION"].startswith("19.44."))
        self.assertTrue(pins["SDK_COMPONENT"].endswith("." + pins["WINDOWS_SDK"].split(".")[2]))
        self.assertEqual(mm.HOOK_PACK_VERSION, 2)


class Workflow(unittest.TestCase):
    def setUp(self):
        self.text = text_of(".github/workflows/hookpack.yml")

    def test_actions_pinned_by_commit(self):
        uses = re.findall(r"^\s*(?:-\s*)?uses:\s*(\S+)", self.text, re.M)
        self.assertTrue(uses)
        for action in uses:
            self.assertRegex(action, r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$")

    def test_read_only_token_except_the_release_job(self):
        self.assertRegex(self.text, r"(?m)^permissions:\n  contents: read$")
        self.assertEqual(self.text.count("contents: write"), 1)
        release = self.text[self.text.index("\n  release:"):]
        self.assertIn("contents: write", release)
        self.assertIn("--draft", release)
        self.assertNotIn("contents: write", self.text[:self.text.index("\n  release:")])

    def test_a_release_only_from_a_tag_or_a_manual_run_on_main(self):
        release = self.text[self.text.index("\n  release:"):]
        self.assertIn("startsWith(github.ref, 'refs/tags/hook-pack-') ||", release)
        self.assertIn("(github.event_name == 'workflow_dispatch' && inputs.draft_release && "
                      "github.ref == 'refs/heads/main')", release)
        self.assertRegex(self.text, r"(?m)^      draft_release:\n(?:        .*\n)*        default: false$")
        self.assertIn('where=(--verify-tag)', release)
        self.assertIn('where=(--target "$SHA")', release)

    def test_build_job_pins_the_toolset_and_builds_twice(self):
        build = self.text[self.text.index("\n  build:"):self.text.index("\n  release:")]
        self.assertIn("runs-on: windows-2022", build)
        self.assertIn("vs_installer.exe", build)
        self.assertIn("$pins.VC_COMPONENT", build)
        self.assertIn('cmd /d /c "call a\\tools\\msvc_env.cmd"', build)
        # the toolset step comes before every build step
        self.assertLess(build.index("msvc_env.cmd"), build.index("build_hook.cmd"))
        for folder in ("a", "second\\b"):
            self.assertIn('cmd /d /c "%s\\build_hook.cmd"' % folder, build)
            self.assertIn('cmd /d /c "%s\\build_plugin.cmd"' % folder, build)
            self.assertIn("python -I %s\\tools\\make_manifest.py build" % folder, build)
        self.assertIn("make_manifest.py compare a\\out second\\b\\out", build)
        self.assertIn('python-version: "3.12"', build)

    def test_tests_run_on_312_and_314(self):
        tests = self.text[self.text.index("\n  tests:"):self.text.index("\n  build:")]
        self.assertIn('python: ["3.12", "3.14"]', tests)
        self.assertIn("python -I $test.FullName", tests)


if __name__ == "__main__":
    unittest.main()
