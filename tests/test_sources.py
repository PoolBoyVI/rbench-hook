# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The rbench contributors
"""Tests that the source snapshots are upstream's, unchanged, and that every licence text is there.
The git checks skip outside a git checkout (for example in an unpacked source zip).
Run alone: python -I tests/test_sources.py"""

import hashlib
import os
import re
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import make_manifest as mm  # noqa: E402

GPL_SHA256 = "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986"  # the FSF's verbatim GPL-3.0 text
# Each licence text of LICENSES/ and the snapshot file it is copied from.
LICENCE_SOURCES = {
    "CC-BY-4.0.txt": "src/scripthook-vi/nativedb/db/LICENSE",
    "MinHook-BSD-2-Clause.txt": "src/deps/minhook/LICENSE.txt",
    "DearImGui-MIT.txt": "src/deps/imgui/LICENSE.txt",
    "Zycore-MIT.txt": "src/deps/zycore/LICENSE",
    "Zydis-MIT.txt": "src/deps/zydis/LICENSE",
    "VIrage-MIT.txt": "src/virage-plugin/LICENSE",
}


def read(relative):
    with open(os.path.join(ROOT, *relative.split("/")), "rb") as handle:
        return handle.read()


def git(*args):
    return subprocess.run(["git", "-C", ROOT, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          check=True).stdout.decode("utf-8", "replace").strip()


def in_git_checkout():
    try:
        return git("rev-parse", "--is-inside-work-tree") == "true" and \
            os.path.samefile(git("rev-parse", "--show-toplevel"), ROOT)
    except (OSError, subprocess.CalledProcessError):
        return False


@unittest.skipUnless(in_git_checkout(), "not a git checkout of rbench-hook (or git is not installed)")
class SnapshotTrees(unittest.TestCase):
    def test_each_snapshot_is_the_recorded_tree(self):
        for name, source in mm.SOURCES.items():
            with self.subTest(name=name):
                self.assertEqual(git("rev-parse", "HEAD:" + source["path"]), source["tree"])

    def test_four_snapshots_equal_upstream_trees_zydis_lacks_only_its_gitlink(self):
        for name, source in mm.SOURCES.items():
            if name == "zydis":
                self.assertNotEqual(source["tree"], source["upstream_tree"])
                self.assertEqual(git("ls-tree", "HEAD:" + source["path"] + "/dependencies"),
                                 "100644 blob dbc7b58940a23c542fb98cf0fb855f7931cdb966\tzycore.wrap")
            else:
                self.assertEqual(source["tree"], source["upstream_tree"], name)

    def test_snapshots_have_no_uncommitted_change(self):
        paths = [source["path"] for source in mm.SOURCES.values()]
        paths += [mm.PLUGIN_SOURCE["path"] + "/" + name for name in mm.PLUGIN_SOURCE["blobs"]]
        self.assertEqual(git("status", "--porcelain", "--", *paths), "")


class PluginSources(unittest.TestCase):
    def test_plugin_files_are_virages_blobs(self):
        for name, blob in mm.PLUGIN_SOURCE["blobs"].items():
            data = read(mm.PLUGIN_SOURCE["path"] + "/" + name)
            with self.subTest(name=name):
                self.assertEqual(hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest(), blob)

    def test_plugin_folder_holds_only_those_files_and_the_build_project(self):
        folder = os.path.join(ROOT, *mm.PLUGIN_SOURCE["path"].split("/"))
        self.assertEqual(sorted(os.listdir(folder)), sorted(list(mm.PLUGIN_SOURCE["blobs"]) + ["CMakeLists.txt"]))

    def test_build_project_uses_the_sdk_of_the_snapshot_and_the_reproducible_flags(self):
        text = read(mm.PLUGIN_SOURCE["path"] + "/CMakeLists.txt").decode("ascii")
        self.assertIn('include("${CMAKE_CURRENT_LIST_DIR}/../scripthook-vi/sdk/cmake/ShviMod.cmake")', text)
        self.assertIn("add_compile_options(/Brepro)", text)
        self.assertIn("add_link_options(/Brepro /PDBALTPATH:%_PDB%)", text)
        self.assertIn('shvi_add_mod(benchmark_flyover SOURCES "${PLUGIN_SOURCES}/benchmark_flyover.cpp" NO_INSTALL)', text)


class SnapshotContents(unittest.TestCase):
    """Checks that hold in a checkout and in an unpacked source zip."""

    def test_dependency_commits_are_the_ones_scripthook_vi_pins(self):
        cmake = read("src/scripthook-vi/CMakeLists.txt").decode("utf-8")
        for name in ("minhook", "imgui"):
            match = re.search(r"FetchContent_Declare\(%s\s+GIT_REPOSITORY \S+\s+GIT_TAG\s+([0-9a-f]{40})" % name, cmake)
            self.assertIsNotNone(match, name)
            self.assertEqual(match.group(1), mm.SOURCES[name]["commit"])
        for name, variable in (("zycore", "SHVI_ZYCORE_COMMIT"), ("zydis", "SHVI_ZYDIS_COMMIT")):
            match = re.search(r"set\(%s\s+([0-9a-f]{40})\)" % variable, cmake)
            self.assertIsNotNone(match, name)
            self.assertEqual(match.group(1), mm.SOURCES[name]["commit"])

    def test_inputs_of_the_build_exist(self):
        for relative in ("src/scripthook-vi/sdk/cmake/ShviMod.cmake", "src/scripthook-vi/src/core/core_main.cpp",
                         "src/scripthook-vi/crossmap/gta6_xbox_1.0.2.1.json",
                         "src/scripthook-vi/nativedb/db/1794606036/native_table_full.json",
                         "src/deps/minhook/src/hook.c", "src/deps/imgui/imgui.cpp",
                         "src/deps/imgui/backends/imgui_impl_dx12.cpp", "src/deps/zycore/CMakeLists.txt",
                         "src/deps/zydis/CMakeLists.txt"):
            self.assertTrue(os.path.isfile(os.path.join(ROOT, *relative.split("/"))), relative)

    def test_abi_is_1_10(self):
        self.assertEqual(mm.abi_of_snapshot(ROOT), "1.10")


class Licences(unittest.TestCase):
    def test_gpl_text_is_the_fsf_text(self):
        data = read("LICENSES/GPL-3.0-or-later.txt")
        self.assertEqual(hashlib.sha256(data).hexdigest(), GPL_SHA256)
        # ScriptHook VI's LICENSE is the same text with one more newline at the end
        self.assertEqual(read("src/scripthook-vi/LICENSE"), data + b"\n")

    def test_each_licence_text_is_the_snapshots_own(self):
        for name, source in LICENCE_SOURCES.items():
            with self.subTest(name=name):
                self.assertEqual(read("LICENSES/" + name), read(source))

    def test_licences_folder_holds_exactly_these_and_notice_names_each(self):
        names = sorted(os.listdir(os.path.join(ROOT, "LICENSES")))
        self.assertEqual(names, sorted(list(LICENCE_SOURCES) + ["GPL-3.0-or-later.txt"]))
        notice = read("NOTICE.md").decode("utf-8")
        for name in names:
            self.assertIn("LICENSES/" + name, notice)
        for source in mm.SOURCES.values():
            self.assertIn(source["commit"], notice)
        self.assertIn(mm.PLUGIN_SOURCE["commit"], notice)


if __name__ == "__main__":
    unittest.main()
