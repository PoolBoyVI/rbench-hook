# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The rbench contributors
"""Tests of tools/patch_plugin.py: the patches of this repository on the snapshot, and constructed patches.
Run alone: python -I tests/test_patch_plugin.py"""

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import patch_plugin as pp  # noqa: E402

HEAD = "Why.\n\n--- a/src/virage-plugin/a.cpp\n+++ b/src/virage-plugin/a.cpp\n"
PATCH = HEAD + "@@ -2,3 +2,4 @@\n two\n-three\n+THREE\n+more\n four\n"


def read(path):
    with open(path, "rb") as handle:
        return handle.read()


class RepositoryPatches(unittest.TestCase):
    def test_only_the_cut_argument_of_the_camera_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            target = os.path.join(folder, "plugin-src")
            self.assertEqual(pp.make_sources(ROOT, target), pp.patch_names(ROOT))
            self.assertEqual(sorted(os.listdir(target)),
                             ["benchmark_flyover.cpp", "benchmark_route.hpp", "benchmark_scene.hpp"])
            changed = []
            for name in os.listdir(target):
                old = read(os.path.join(ROOT, "src", "virage-plugin", name)).decode("utf-8").splitlines()
                new = read(os.path.join(target, name)).decode("utf-8").splitlines()
                self.assertEqual(len(old), len(new))
                changed += [(a.strip(), b.strip()) for a, b in zip(old, new) if a != b]
        self.assertEqual(changed, [("N::CAM::SET_CAM_ROT(cam_, {look_pitch, 0, heading, 0}, 2, true);",
                                    "N::CAM::SET_CAM_ROT(cam_, {look_pitch, 0, heading, 0}, 2, false);")])


class ConstructedPatches(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "repository")
        self.target = os.path.join(self.tmp.name, "out", "plugin-src")
        os.makedirs(os.path.join(self.root, "src", "virage-plugin"))
        os.makedirs(os.path.join(self.root, "patches"))
        self.write("src/virage-plugin/a.cpp", b"one\ntwo\nthree\nfour\nfive\n")

    def write(self, relative, data):
        with open(os.path.join(self.root, *relative.split("/")), "wb") as handle:
            handle.write(data)

    def result(self):
        names = pp.make_sources(self.root, self.target)
        return names, read(os.path.join(self.target, "a.cpp"))

    def test_no_patch_copies_the_sources(self):
        self.assertEqual(self.result(), ([], b"one\ntwo\nthree\nfour\nfive\n"))

    def test_patches_are_applied_in_the_order_of_their_names(self):
        self.write("patches/0002-b.patch", (HEAD + "@@ -3 +3 @@\n-THREE\n+3\n").encode())
        self.write("patches/0001-a.patch", PATCH.encode())
        self.assertEqual(self.result(), (["0001-a.patch", "0002-b.patch"], b"one\ntwo\n3\nmore\nfour\nfive\n"))

    def test_the_line_ends_of_the_file_are_kept(self):
        self.write("src/virage-plugin/a.cpp", b"one\r\ntwo\r\nthree\r\nfour\r\nfive\r\n")
        self.write("patches/a.patch", PATCH.encode())
        self.assertEqual(self.result()[1], b"one\r\ntwo\r\nTHREE\r\nmore\r\nfour\r\nfive\r\n")

    def test_a_stale_target_is_made_anew(self):
        os.makedirs(self.target)
        with open(os.path.join(self.target, "old.cpp"), "wb") as handle:
            handle.write(b"left over")
        self.result()
        self.assertEqual(os.listdir(self.target), ["a.cpp"])

    def test_patches_that_do_not_fit_are_refused(self):
        cases = {
            "other text": (HEAD + "@@ -2 +2 @@\n-too\n+2\n", "line 2 is not what the patch expects"),
            "other place": (PATCH.replace("-2,3 +2,4", "-1,3 +1,4"), "line 1 is not what the patch expects"),
            "beyond the end": (HEAD + "@@ -9 +9 @@\n-two\n+2\n", "line 9 is not what the patch expects"),
            "cut short": (PATCH.replace(" four\n", ""), "the hunk ends too early"),
            "another folder": (PATCH.replace("src/virage-plugin", "src/scripthook-vi"), "expected '--- a/src/virage-plugin/"),
            "another file": (PATCH.replace("a.cpp", "b.cpp"), "has no file b.cpp"),
            "a new file": (PATCH.replace("--- a/src/virage-plugin/a.cpp", "--- /dev/null"), "expected '--- a/src/virage-plugin/"),
            "words only": ("Nothing here.\n", "holds no change"),
        }
        for name, (text, message) in cases.items():
            with self.subTest(case=name):
                self.write("patches/a.patch", text.encode())
                with self.assertRaises(pp.PatchError) as caught:
                    self.result()
                self.assertIn(message, str(caught.exception))
                self.assertFalse(os.path.exists(self.target))


if __name__ == "__main__":
    unittest.main()
