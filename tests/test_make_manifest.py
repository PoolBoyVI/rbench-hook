# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The rbench contributors
"""Tests of tools/make_manifest.py with constructed PE files, CMake build trees and repositories, and
(when a local build exists in out/) of the real hook pack. Run alone:
python -I tests/test_make_manifest.py"""

import hashlib
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import make_manifest as mm  # noqa: E402
import make_natives  # noqa: E402

PINS = ("# constructed pins\nVC_COMPONENT=Example.Component\nVCVARS_VER=14.44\nCL_VERSION={cl}\n"
        "WINDOWS_SDK=10.0.26100.0\nSDK_COMPONENT=Example.SDK\nGENERATOR=Visual Studio 17 2022\n"
        "RUNNER_IMAGE=windows-2022\n")
QUIET_ENV = {"USERNAME": "builder-x", "COMPUTERNAME": "HOST-X"}


def make_pe(exports=(), machine=0x8664, dll=True):
    """A minimal PE32+ image with one section that holds an export directory naming `exports`."""
    section_rva, section_raw = 0x1000, 0x200
    names = [name.encode("ascii") + b"\0" for name in exports]
    directory = 40
    names_array = directory
    strings = names_array + 4 * len(names)
    body = bytearray(strings + sum(len(name) for name in names))
    offsets = []
    position = strings
    for name in names:
        body[position:position + len(name)] = name
        offsets.append(section_rva + position)
        position += len(name)
    struct.pack_into("<IIHHIIIIIII", body, 0, 0, 0, 0, 0, 0, 1, len(names), len(names), 0,
                     section_rva + names_array, 0)
    for index, rva in enumerate(offsets):
        struct.pack_into("<I", body, names_array + 4 * index, rva)
    data = bytearray(section_raw + len(body))
    data[0:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x40)
    data[0x40:0x44] = b"PE\0\0"
    characteristics = 0x0022 | (0x2000 if dll else 0)
    struct.pack_into("<HHIIIHH", data, 0x44, machine, 1, 0, 0, 0, 240, characteristics)
    opt = 0x58
    struct.pack_into("<H", data, opt, 0x20B)
    if exports:
        struct.pack_into("<II", data, opt + 112, section_rva, len(body))
    section = opt + 240
    data[section:section + 8] = b".edata\0\0"
    struct.pack_into("<IIII", data, section + 8, len(body), section_rva, len(body), section_raw)
    data[section_raw:] = body
    return bytes(data)


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data if isinstance(data, bytes) else data.encode("utf-8"))


def make_build_tree(folder, project, cl="19.44.35230", tools="14.44.35207", sdk="10.0.26100.0", brepro=True,
                    generator="Visual Studio 17 2022", pathmap=True):
    write(os.path.join(folder, "CMakeCache.txt"), "# cache\nCMAKE_GENERATOR:INTERNAL=%s\n" % generator)
    write(os.path.join(folder, "CMakeFiles", "3.31.6", "CMakeCXXCompiler.cmake"),
          'set(CMAKE_CXX_COMPILER "/vs/VC/Tools/MSVC/%s/bin/Hostx64/x64/cl.exe")\n'
          'set(CMAKE_CXX_COMPILER_VERSION "%s.0")\n' % (tools, cl))
    options = "/Brepro /PDBALTPATH:%%%%_PDB%%%%" if brepro else "/machine:x64"
    if pathmap:
        options += " /experimental:deterministic /pathmap:/x/src=\\rbench-hook\\src"
    write(os.path.join(folder, project), "<Project><WindowsTargetPlatformVersion>%s</WindowsTargetPlatformVersion>"
                                         "<AdditionalOptions>%s</AdditionalOptions></Project>" % (sdk, options))


def natives_table(names):
    table = {"_about": "constructed", "build": {"pe_timestamp": make_natives.PE_TIMESTAMP},
             "natives": {name: {"rva": "0x1", "id": "0x2", "args": 0} for name in names}}
    return make_natives.render(table)


def make_fake_repo(base, cl="19.99.11111"):
    """A constructed repository and build output: (root, out)."""
    root = os.path.join(base, "repo")
    out = os.path.join(base, "out")
    write(os.path.join(root, "toolchain.env"), PINS.format(cl=cl))
    write(os.path.join(root, "src", "scripthook-vi", "sdk", "include", "shvi", "shvi.h"),
          "#define SHVI_ABI_MAJOR 1\n#define SHVI_ABI_MINOR 10\n")
    for name in make_natives.PLUGIN_SOURCES:
        write(os.path.join(root, "src", "virage-plugin", name), "void f() { N::NS::ALPHA_ONE(); N::NS::BETA_TWO(); }\n")
    write(os.path.join(root, "LICENSES", "Example-MIT.txt"), "constructed licence text\n")
    write(os.path.join(root, "NOTICE.md"), "constructed notice, see https://example.org/x\n")
    make_build_tree(os.path.join(out, "build", "hook"), "shvi_core.vcxproj", cl=cl)
    make_build_tree(os.path.join(out, "build", "plugin"), "benchmark_flyover.vcxproj", cl=cl)
    write(os.path.join(out, "pack", "shvi_core.dll"), make_pe(("shvi_core_start", "shvi_get_api", "zz")))
    write(os.path.join(out, "pack", "plugins", "benchmark_flyover.asi"), make_pe(("shvi_plugin_load",)))
    write(os.path.join(out, "pack", "natives", "1794606036.json"), natives_table(["ALPHA_ONE", "BETA_TWO", "GAMMA"]))
    write(os.path.join(base, "source.zip"), mm.make_zip([("s/readme.txt", b"constructed source", 0o100644)]))
    return root, out


def git_available():
    try:
        subprocess.run(["git", "--version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
        return True
    except (OSError, subprocess.CalledProcessError):
        return False


def git(root, *args):
    return subprocess.run(["git", "-C", root, "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                           "-c", "core.autocrlf=false", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          check=True).stdout


class Pins(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "toolchain.env")

    def test_reads_key_value_lines(self):
        write(self.path, PINS.format(cl="19.1.2"))
        pins = mm.read_pins(self.path)
        self.assertEqual(pins["CL_VERSION"], "19.1.2")
        self.assertEqual(pins["GENERATOR"], "Visual Studio 17 2022")

    def test_bad_line_and_missing_key_refused(self):
        write(self.path, "VC_COMPONENT x\n")
        with self.assertRaisesRegex(mm.PackError, "line 1 is not KEY=VALUE"):
            mm.read_pins(self.path)
        write(self.path, "VC_COMPONENT=x\n")
        with self.assertRaisesRegex(mm.PackError, "has no VCVARS_VER"):
            mm.read_pins(self.path)

    def test_repository_pins_are_the_designed_toolchain(self):
        pins = mm.read_pins(os.path.join(ROOT, "toolchain.env"))
        self.assertEqual(pins["VC_COMPONENT"], "Microsoft.VisualStudio.Component.VC.14.44.17.14.x86.x64")
        self.assertEqual(pins["VCVARS_VER"], "14.44")
        self.assertEqual(pins["CL_VERSION"], "19.44.35230")
        self.assertEqual(pins["GENERATOR"], "Visual Studio 17 2022")
        self.assertEqual(pins["RUNNER_IMAGE"], "windows-2022")
        self.assertIn(pins["CL_VERSION"], mm.CROSS_CHECK)


class Toolchain(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        write(os.path.join(self.tmp.name, "toolchain.env"), PINS.format(cl="19.44.35230"))
        self.pins = mm.read_pins(os.path.join(self.tmp.name, "toolchain.env"))

    def test_facts_of_a_build_tree(self):
        folder = os.path.join(self.tmp.name, "b")
        make_build_tree(folder, "x.vcxproj")
        facts = mm.build_tree_facts(folder, "x.vcxproj")
        self.assertEqual(facts, {"generator": "Visual Studio 17 2022", "cl_version": "19.44.35230",
                                 "msvc_tools": "14.44.35207", "windows_sdk": "10.0.26100.0", "brepro": True,
                                 "pathmap": True})
        self.assertEqual(mm.check_toolchain(facts, self.pins, "x", pathmap=True), [])

    def test_core_build_needs_the_path_map(self):
        folder = os.path.join(self.tmp.name, "b")
        make_build_tree(folder, "x.vcxproj", pathmap=False)
        facts = mm.build_tree_facts(folder, "x.vcxproj")
        self.assertEqual(mm.check_toolchain(facts, self.pins, "plugin build"), [])
        self.assertEqual(mm.check_toolchain(facts, self.pins, "hook build", pathmap=True),
                         ["hook build: the project was not built with /experimental:deterministic and /pathmap"])

    def test_every_difference_named(self):
        folder = os.path.join(self.tmp.name, "b")
        make_build_tree(folder, "x.vcxproj", cl="19.44.35211", tools="14.43.34808", sdk="10.0.20348.0",
                        brepro=False, generator="Ninja")
        problems = mm.check_toolchain(mm.build_tree_facts(folder, "x.vcxproj"), self.pins, "plugin build")
        self.assertEqual(len(problems), 5)
        self.assertTrue(all(problem.startswith("plugin build: ") for problem in problems))
        self.assertIn("cl 19.44.35211, pinned 19.44.35230", " ".join(problems))

    def test_missing_tree_refused(self):
        with self.assertRaisesRegex(mm.PackError, "no CMake build tree"):
            mm.build_tree_facts(os.path.join(self.tmp.name, "none"), "x.vcxproj")

    def test_runner_image(self):
        env = {"GITHUB_ACTIONS": "true", "ImageVersion": "20261201.1.0"}
        self.assertEqual(mm.runner_image(self.pins, env), "windows-2022 20261201.1.0")
        self.assertEqual(mm.runner_image(self.pins, {}), "local build (not windows-2022)")


class PeFiles(unittest.TestCase):
    def test_exports_machine_and_dll_flag(self):
        facts = mm.pe_facts(make_pe(("b_second", "a_first")))
        self.assertEqual(facts, {"machine": 0x8664, "dll": True, "exports": ["a_first", "b_second"]})

    def test_check_pe_names_each_problem(self):
        self.assertEqual(mm.check_pe(mm.CORE, make_pe(("shvi_core_start", "shvi_get_api"))), [])
        problems = mm.check_pe(mm.CORE, make_pe(("other",), machine=0x14C, dll=False))
        self.assertEqual(problems, ["shvi_core.dll: machine 0x14c, not x64", "shvi_core.dll: not a DLL",
                                    "shvi_core.dll: does not export shvi_core_start",
                                    "shvi_core.dll: does not export shvi_get_api"])
        self.assertEqual(mm.check_pe(mm.PLUGIN, b"not a pe at all, just text" * 4),
                         ["plugins/benchmark_flyover.asi: not a PE file (no MZ header)"])


class MachinePathScan(unittest.TestCase):
    def test_literals_paths_and_user_folders_found(self):
        literals = mm.machine_literals("/work/folder-one", "/work/out-two", {"USERNAME": "someone", "COMPUTERNAME": "abc"})
        self.assertIn("someone", literals)
        self.assertNotIn("abc", literals)  # too short to search for
        texts = ["built in /work/folder-one/src", "by SOMEONE", "D:\\a\\b.pdb", "e:/a/x", "\\Users\\x", "fine text"]
        hits = mm.scan_text(texts, literals)
        self.assertEqual(len(hits), 5)
        self.assertTrue(any("drive path" in hit for hit in hits))
        self.assertTrue(any("user folder" in hit for hit in hits))

    def test_urls_and_the_windows_folder_are_not_machine_paths(self):
        texts = ["https://example.org/a", "file://x", "C:\\Windows\\Fonts\\", "abc:\\x", "0x1:2", "%%%shvi_core.pdb%%%"]
        self.assertEqual(mm.scan_text(texts, []), [])

    def test_utf16_strings_are_scanned(self):
        data = b"\0\0" + "D:\\a\\x.pdb".encode("utf-16-le") + b"\0\0"
        self.assertEqual(len(mm.scan_files({"f.dll": data}, [])), 1)


class Zips(unittest.TestCase):
    def test_same_entries_same_bytes_whatever_the_order(self):
        entries = [("b.txt", b"two", 0o100644), ("a/x.bin", b"\0\1", 0o100755)]
        first = mm.make_zip(entries)
        self.assertEqual(first, mm.make_zip(list(reversed(entries))))
        with zipfile.ZipFile(io.BytesIO(first)) as archive:
            self.assertEqual(archive.namelist(), ["a/x.bin", "b.txt"])
            info = archive.getinfo("a/x.bin")
            self.assertEqual(info.date_time, mm.ZIP_DATE)
            self.assertEqual(info.create_system, 3)
            self.assertEqual(info.external_attr >> 16, 0o100755)
            self.assertEqual(info.compress_type, zipfile.ZIP_STORED)
        deflated = mm.make_zip(entries, zipfile.ZIP_DEFLATED, b"comment")
        with zipfile.ZipFile(io.BytesIO(deflated)) as archive:
            self.assertEqual(archive.read("b.txt"), b"two")
            self.assertEqual(archive.comment, b"comment")

    def _pack(self, files):
        manifest = {"schema": mm.SCHEMA, "plugin": {"file": mm.PLUGIN}, "natives": {"file": mm.NATIVES},
                    "files": {name: {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
                              for name, data in files.items()}}
        entries = [(name, data, 0o100644) for name, data in files.items()]
        entries.append((mm.MANIFEST, mm.manifest_bytes(manifest), 0o100644))
        return manifest, entries

    def test_verify_zip(self):
        files = {mm.CORE: b"core", mm.PLUGIN: b"plugin", mm.NATIVES: b"{}"}
        manifest, entries = self._pack(files)
        self.assertEqual(mm.verify_zip(mm.make_zip(entries), manifest), [])
        # one byte changed: the file is named
        changed = [(n, (b"cORE" if n == mm.CORE else d), m) for n, d, m in entries]
        self.assertEqual(mm.verify_zip(mm.make_zip(changed)), ["shvi_core.dll differs from its hook-pack.json entry"])
        # unlisted and missing files
        extra = entries + [("extra.txt", b"x", 0o100644)]
        self.assertEqual(mm.verify_zip(mm.make_zip(extra)), ["extra.txt is in the zip but not listed"])
        missing = [entry for entry in entries if entry[0] != mm.PLUGIN]
        self.assertIn("plugins/benchmark_flyover.asi is listed but not in the zip", mm.verify_zip(mm.make_zip(missing)))
        self.assertEqual(mm.verify_zip(mm.make_zip([("a", b"b", 0o100644)])), ["the zip has no hook-pack.json"])
        other = dict(manifest, version=2)
        self.assertEqual(mm.verify_zip(mm.make_zip(entries), other),
                         ["the zip's hook-pack.json differs from the given manifest"])


class Build(unittest.TestCase):
    """build(), compare() and main() on a constructed repository and build output."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root, self.out = make_fake_repo(self.tmp.name)
        self.source = os.path.join(self.tmp.name, "source.zip")

    def build(self, **kwargs):
        kwargs.setdefault("source_zip", self.source)
        kwargs.setdefault("environ", QUIET_ENV)
        return mm.build(self.root, self.out, **kwargs)

    def test_build_writes_manifest_zips_and_sums(self):
        manifest = self.build()
        self.assertEqual(manifest["schema"], "rbench-hookpack-1")
        self.assertEqual(manifest["version"], mm.HOOK_PACK_VERSION)
        self.assertEqual(manifest["shvi"]["abi"], "1.10")
        self.assertEqual(manifest["shvi"]["commit"], mm.SOURCES["scripthook-vi"]["commit"])
        self.assertEqual(sorted(manifest["shvi"]["deps"]), ["imgui", "minhook", "zycore", "zydis"])
        self.assertEqual(manifest["plugin"], {"project": "VIrage", "commit": mm.PLUGIN_SOURCE["commit"],
                                              "file": "plugins/benchmark_flyover.asi"})
        self.assertEqual(manifest["natives"], {"file": "natives/1794606036.json", "entries": 3, "required_present": 2})
        self.assertEqual(manifest["toolchain"], {
            "runner_image": "local build (not windows-2022)", "vc_component": "Example.Component", "vcvars_ver": "14.44",
            "cl_version": "19.99.11111", "generator": "Visual Studio 17 2022", "flags": ["/Brepro", "/PDBALTPATH:%_PDB%"],
            "core_flags": ["/experimental:deterministic", "/pathmap:<repository>\\src=\\rbench-hook\\src"]})
        self.assertEqual(sorted(manifest["files"]), ["LICENSES/Example-MIT.txt", "NOTICE.md", mm.NATIVES, mm.PLUGIN, mm.CORE])
        with open(self.source, "rb") as handle:
            self.assertEqual(manifest["source_zip"], {"name": "hook-pack-2-source.zip",
                                                      "sha256": hashlib.sha256(handle.read()).hexdigest()})
        with open(os.path.join(self.out, "hook-pack.json"), "rb") as handle:
            text = handle.read()
        self.assertEqual(json.loads(text), manifest)
        with open(os.path.join(self.out, "hook-pack-2.zip"), "rb") as handle:
            pack = handle.read()
        self.assertEqual(mm.verify_zip(pack, manifest), [])
        with open(os.path.join(self.out, "SHA256SUMS.txt"), encoding="ascii") as handle:
            sums = handle.read().splitlines()
        self.assertEqual([line.split("  ")[1] for line in sums],
                         ["hook-pack-2-source.zip", "hook-pack-2.zip", "hook-pack.json"])
        self.assertIn("%s  hook-pack-2.zip" % hashlib.sha256(pack).hexdigest(), sums)
        # the pack folder mirrors the zip
        listed = sorted(os.path.relpath(os.path.join(folder, name), os.path.join(self.out, "pack")).replace(os.sep, "/")
                        for folder, _, names in os.walk(os.path.join(self.out, "pack")) for name in names)
        self.assertEqual(listed, sorted(list(manifest["files"]) + ["hook-pack.json"]))

    def test_two_builds_in_different_folders_compare_equal(self):
        self.build()
        root_b, out_b = make_fake_repo(os.path.join(self.tmp.name, "second", "b"))
        mm.build(root_b, out_b, source_zip=self.source, environ=QUIET_ENV)
        self.assertEqual(mm.compare(self.out, out_b), [])
        with open(os.path.join(out_b, "pack", "shvi_core.dll"), "r+b") as handle:
            handle.seek(0x300)
            handle.write(b"\x01")
        mm.build(root_b, out_b, source_zip=self.source, environ=QUIET_ENV)
        differences = mm.compare(self.out, out_b)
        self.assertTrue(any(line.startswith("file shvi_core.dll") for line in differences))
        self.assertTrue(any(line.startswith("hook-pack-2.zip") for line in differences))

    def test_rebuild_gives_identical_bytes_and_removes_stale_pack_files(self):
        self.build()
        with open(os.path.join(self.out, "hook-pack-2.zip"), "rb") as handle:
            first = handle.read()
        write(os.path.join(self.out, "pack", "stale.pdb"), b"left over")
        self.build()
        with open(os.path.join(self.out, "hook-pack-2.zip"), "rb") as handle:
            self.assertEqual(handle.read(), first)
        self.assertFalse(os.path.exists(os.path.join(self.out, "pack", "stale.pdb")))

    def test_problems_are_collected_and_nothing_is_written(self):
        write(os.path.join(self.out, "pack", "natives", "1794606036.json"), natives_table(["ALPHA_ONE"]))
        write(os.path.join(self.out, "pack", "plugins", "benchmark_flyover.asi"), make_pe(("other",)))
        make_build_tree(os.path.join(self.out, "build", "plugin"), "benchmark_flyover.vcxproj", cl="19.1.1")
        with self.assertRaises(mm.PackError) as caught:
            self.build()
        text = str(caught.exception)
        self.assertIn("BETA_TWO: the plugin calls it, the table lacks it", text)
        self.assertIn("does not export shvi_plugin_load", text)
        self.assertIn("plugin build: cl 19.1.1, pinned 19.99.11111", text)
        self.assertFalse(os.path.exists(os.path.join(self.out, "hook-pack.json")))

    def test_machine_path_in_a_pack_file_refused(self):
        write(os.path.join(self.root, "NOTICE.md"), "built in %s\n" % self.out)
        with self.assertRaisesRegex(mm.PackError, "NOTICE.md: .* holds"):
            self.build()

    def test_cross_check_with_the_known_compiler(self):
        root, out = make_fake_repo(os.path.join(self.tmp.name, "known"), cl="19.44.35230")
        known = {"19.44.35230": {mm.PLUGIN: ("0123abcd", 1)}}
        with mock.patch.object(mm, "CROSS_CHECK", known):
            with self.assertRaisesRegex(mm.PackError, "with cl 19.44.35230 it must be 0123abcd, 1 bytes"):
                mm.build(root, out, source_zip=self.source, environ=QUIET_ENV)

    def test_missing_built_file_named(self):
        os.remove(os.path.join(self.out, "pack", "shvi_core.dll"))
        with self.assertRaisesRegex(mm.PackError, "shvi_core.dll is missing"):
            self.build()

    def test_main_build_compare_verify_version(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = mm.main(["build", "--root", self.root, "--out", self.out, "--source-zip", self.source,
                            "--runner-image", "image-x"])
        self.assertEqual(code, 0, stderr.getvalue())
        self.assertIn("hook-pack-2.zip", stdout.getvalue())
        with open(os.path.join(self.out, "hook-pack.json"), encoding="ascii") as handle:
            self.assertEqual(json.load(handle)["toolchain"]["runner_image"], "image-x")
        with redirect_stdout(stdout), redirect_stderr(stderr):
            self.assertEqual(mm.main(["compare", self.out, self.out]), 0)
            self.assertEqual(mm.main(["verify", os.path.join(self.out, "hook-pack-2.zip"),
                                      "--manifest", os.path.join(self.out, "hook-pack.json")]), 0)
            self.assertEqual(mm.main(["compare", self.out, os.path.join(self.tmp.name, "none")]), 1)
        version = io.StringIO()
        with redirect_stdout(version):
            self.assertEqual(mm.main(["version"]), 0)
        self.assertEqual(version.getvalue().strip(), str(mm.HOOK_PACK_VERSION))


@unittest.skipUnless(git_available(), "git is not installed")
class SourceZip(unittest.TestCase):
    """The source zip of a constructed git repository."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = os.path.join(self.tmp.name, "repo")
        os.makedirs(self.repo)
        git(self.repo, "init", "-q")
        write(os.path.join(self.repo, ".gitattributes"), "* -text\n")
        write(os.path.join(self.repo, "a.txt"), b"line one\r\nline two\n")
        write(os.path.join(self.repo, "tools", "run.sh"), b"#!/bin/sh\necho constructed\n")
        git(self.repo, "add", ".")
        git(self.repo, "update-index", "--chmod=+x", "tools/run.sh")
        git(self.repo, "commit", "-q", "-m", "constructed")

    def test_every_blob_byte_for_byte_with_mode_and_commit(self):
        data, commit = mm.source_zip_bytes(self.repo)
        self.assertEqual(data, mm.source_zip_bytes(self.repo)[0])
        self.assertEqual(commit, git(self.repo, "rev-parse", "HEAD").decode("ascii").strip())
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            self.assertEqual(archive.namelist(), ["hook-pack-2-source/.gitattributes", "hook-pack-2-source/a.txt",
                                                  "hook-pack-2-source/tools/run.sh"])
            self.assertEqual(archive.read("hook-pack-2-source/a.txt"), b"line one\r\nline two\n")
            self.assertEqual(archive.getinfo("hook-pack-2-source/tools/run.sh").external_attr >> 16, 0o100755)
            self.assertEqual(archive.comment, ("rbench-hook " + commit).encode("ascii"))

    def test_uncommitted_changes_are_listed(self):
        self.assertEqual(mm.working_tree_changes(self.repo), [])
        write(os.path.join(self.repo, "a.txt"), b"changed\n")
        write(os.path.join(self.repo, "new.txt"), b"new\n")
        self.assertEqual(sorted(line[3:] for line in mm.working_tree_changes(self.repo)), ["a.txt", "new.txt"])

    def test_build_refuses_a_dirty_tree_unless_allowed(self):
        root, out = make_fake_repo(os.path.join(self.tmp.name, "pack"))
        git(root, "init", "-q")
        git(root, "add", ".")
        git(root, "commit", "-q", "-m", "constructed")
        write(os.path.join(root, "NOTICE.md"), "changed notice\n")
        with self.assertRaisesRegex(mm.PackError, "the working tree has changes"):
            mm.build(root, out, environ=QUIET_ENV)
        manifest = mm.build(root, out, allow_dirty=True, environ=QUIET_ENV)
        with open(os.path.join(out, "hook-pack-2-source.zip"), "rb") as handle:
            self.assertEqual(manifest["source_zip"]["sha256"], hashlib.sha256(handle.read()).hexdigest())


@unittest.skipUnless(os.path.isfile(os.path.join(ROOT, "out", "hook-pack.json")),
                     "no local build in out/ (build_hook.cmd, build_plugin.cmd, make_natives.py, make_manifest.py build)")
class RealPack(unittest.TestCase):
    """The hook pack a local build left in out/."""

    def setUp(self):
        with open(os.path.join(ROOT, "out", "hook-pack.json"), encoding="ascii") as handle:
            self.manifest = json.load(handle)

    def test_pack_zip_verifies_against_the_manifest(self):
        with open(os.path.join(ROOT, "out", mm.pack_name(self.manifest["version"])), "rb") as handle:
            self.assertEqual(mm.verify_zip(handle.read(), self.manifest), [])

    def test_contents_and_toolchain(self):
        files = self.manifest["files"]
        for name in (mm.CORE, mm.PLUGIN, mm.NATIVES, mm.NOTICE, "LICENSES/GPL-3.0-or-later.txt"):
            self.assertIn(name, files)
        self.assertEqual(self.manifest["natives"], {"file": mm.NATIVES, "entries": 81, "required_present": 39})
        self.assertEqual(self.manifest["toolchain"]["flags"], ["/Brepro", "/PDBALTPATH:%_PDB%"])
        self.assertEqual(self.manifest["toolchain"]["core_flags"], mm.CORE_FLAGS)
        for name, (digest, size) in mm.CROSS_CHECK.get(self.manifest["toolchain"]["cl_version"], {}).items():
            self.assertEqual((files[name]["sha256"], files[name]["bytes"]), (digest, size))

    def test_sums_match_the_outputs(self):
        with open(os.path.join(ROOT, "out", mm.SUMS), encoding="ascii") as handle:
            for line in handle.read().splitlines():
                digest, name = line.split("  ")
                self.assertEqual(mm.sha256_file(os.path.join(ROOT, "out", name)), digest, name)

    def test_shipped_binaries_hold_no_machine_path(self):
        data = {}
        for name in self.manifest["files"]:
            with open(os.path.join(ROOT, "out", "pack", *name.split("/")), "rb") as handle:
                data[name] = handle.read()
        self.assertEqual(mm.scan_files(data, mm.machine_literals(ROOT, os.path.join(ROOT, "out"))), [])


if __name__ == "__main__":
    unittest.main()
