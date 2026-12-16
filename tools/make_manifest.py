#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The rbench contributors
"""Make, compare and verify the hook pack: hook-pack.json (schema rbench-hookpack-1), the pack zip,
the corresponding-source zip and SHA256SUMS.txt.

  python -I tools/make_manifest.py build [--root DIR] [--out DIR] [--runner-image TEXT]
                                         [--source-zip FILE] [--allow-dirty]
      After build_hook.cmd, build_plugin.cmd and make_natives.py have filled <out>\\pack:
      checks the toolchain each CMake build tree really used against toolchain.env, the PE files,
      the native table and (for cl 19.44.35230) the plugin's known hash; copies LICENSES\\ and
      NOTICE.md into the pack; scans every file for machine paths; writes
        <out>\\hook-pack.json, <out>\\hook-pack-<n>.zip, <out>\\hook-pack-<n>-source.zip,
        <out>\\SHA256SUMS.txt.
      The source zip holds every file of the repository's HEAD commit, byte for byte (so the
      working tree must be clean, see --allow-dirty); --source-zip copies an existing one instead
      (a rebuild from a released source zip).
  python -I tools/make_manifest.py compare <out A> <out B>
      Exit 0 when the two builds gave the same files, zips and manifest (two-folder check).
  python -I tools/make_manifest.py verify <hook-pack zip> [--manifest hook-pack.json]
      Exit 0 when every file of the zip matches its hook-pack.json (and that equals --manifest).
  python -I tools/make_manifest.py version
      Prints the hook pack number.

Every zip is written with fixed dates, sorted entries and fixed attributes, so the same inputs and
the same Python give the same bytes. Standard library only; exit code 0 on success, 1 on failure.
"""

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_natives  # noqa: E402  (this folder; -I leaves the script folder off sys.path)

SCHEMA = "rbench-hookpack-1"
HOOK_PACK_VERSION = 1
CORE = "shvi_core.dll"
PLUGIN = "plugins/benchmark_flyover.asi"
NATIVES = make_natives.TABLE_NAME
MANIFEST = "hook-pack.json"
NOTICE = "NOTICE.md"
LICENSES = "LICENSES"
SUMS = "SHA256SUMS.txt"
FLAGS = ["/Brepro", "/PDBALTPATH:%_PDB%"]
# The core build adds these (tools/reproducible.cmake): MSVC hashes the absolute path of a source file into
# the names of its anonymous namespaces, which reach the DLL's RTTI; mapped paths keep the DLL folder-free.
CORE_FLAGS = ["/experimental:deterministic", "/pathmap:<repository>\\src=\\rbench-hook\\src"]
ZIP_DATE = (1980, 1, 1, 0, 0, 0)

# Where every part of the corresponding source comes from. "tree" is the git tree id of the
# folder in this repository; it equals upstream's tree id except for Zydis, whose gitlink
# dependencies/zycore is left out (Zycore is src/deps/zycore, as the pin's CMakeLists.txt does).
SOURCES = {
    "scripthook-vi": {"path": "src/scripthook-vi", "commit": "bfb9a3e3b48bc6299fcce8296d1768f9ef941de9",
                      "tree": "89cb93f8826c8e1f8174d07119aa86ec30f19ea9", "upstream_tree": "89cb93f8826c8e1f8174d07119aa86ec30f19ea9",
                      "licence": "GPL-3.0-or-later; NativeDB data CC-BY-4.0"},
    "minhook": {"path": "src/deps/minhook", "commit": "c3fcafdc10146beb5919319d0683e44e3c30d537", "version": "v1.3.4",
                "tree": "a357396415ecc82988b763434c5856fe6ef35f93", "upstream_tree": "a357396415ecc82988b763434c5856fe6ef35f93",
                "licence": "BSD-2-Clause"},
    "imgui": {"path": "src/deps/imgui", "commit": "c1aaac65e896a45f81f47a4d68f9959e0f86c859", "version": "v1.93.0",
              "tree": "3ee916ad1bc6927a6bb081d230d259f11d070e87", "upstream_tree": "3ee916ad1bc6927a6bb081d230d259f11d070e87",
              "licence": "MIT"},
    "zycore": {"path": "src/deps/zycore", "commit": "0b2432ced0884fd152b471d97ecf0258ff4d859f", "version": "v1.5.2",
               "tree": "c50335ff3b62de66ccc37efe6ea371b7aaff8879", "upstream_tree": "c50335ff3b62de66ccc37efe6ea371b7aaff8879",
               "licence": "MIT"},
    "zydis": {"path": "src/deps/zydis", "commit": "a2278f1d254e492f6a6b39f6cb5d1f5d515659dc", "version": "v4.1.1",
              "tree": "a991c4e088e3a1a96b0b1423450ec1d57fee832f", "upstream_tree": "a0cd31195160339d0e05fd097310db76378664f6",
              "licence": "MIT"},
}
PLUGIN_SOURCE = {
    "project": "VIrage", "commit": "53730c25f7a895fe4cdf76bc2b76a7814ff3f3a5", "path": "src/virage-plugin",
    "licence": "MIT",
    # git blob ids of VIrage's files at that commit (plugins/<name>, LICENSE)
    "blobs": {"benchmark_flyover.cpp": "93c25304b1b86c38fdfb37e350786b3ac0a18333",
              "benchmark_scene.hpp": "884f85696cb33554471331a444b1e66ce06b9ce8",
              "benchmark_route.hpp": "eb764b1c15aba94bdf7c3100f176d32dd8f00153",
              "LICENSE": "d60d6adc86125341cc0fdc94da2cd13e1c49b75d"},
}
# Builds of the same source by the same compiler are byte-identical in any folder; a hash seen
# before with a given cl is a cross-check (the pins are the hashes of the first green CI build).
CROSS_CHECK = {
    "19.44.35230": {PLUGIN: ("e6de9d4944b2dc2e2963880f2e5518b834c9a7c07fc1ec9eb424a8f7a04c33f9", 300544)},
}
EXPORTS = {CORE: ("shvi_core_start", "shvi_get_api"), PLUGIN: ("shvi_plugin_load",)}
ALLOWED_DRIVE_PATHS = ("c:\\windows\\",)


class PackError(Exception):
    """The pack cannot be made or does not verify; the message says why."""


def repo_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def pack_name(version=HOOK_PACK_VERSION):
    return "hook-pack-%d.zip" % version


def source_zip_name(version=HOOK_PACK_VERSION):
    return "hook-pack-%d-source.zip" % version


# ------------------------------------------------------------------ toolchain


def read_pins(path):
    """toolchain.env as a dict: KEY=VALUE lines, # comments."""
    pins = {}
    with open(path, "r", encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            key, sep, value = line.partition("=")
            if not sep or not re.match(r"^[A-Z_]+$", key) or not value:
                raise PackError("toolchain.env line %d is not KEY=VALUE" % number)
            pins[key] = value
    for key in ("VC_COMPONENT", "VCVARS_VER", "CL_VERSION", "WINDOWS_SDK", "GENERATOR", "RUNNER_IMAGE"):
        if key not in pins:
            raise PackError("toolchain.env has no %s" % key)
    return pins


def _read_text(path):
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        return handle.read()


def build_tree_facts(build, project):
    """What a CMake build tree really used: generator, cl version, MSVC tools folder, Windows SDK."""
    cache = os.path.join(build, "CMakeCache.txt")
    if not os.path.isfile(cache):
        raise PackError("no CMake build tree at %s (run the build scripts first)" % build)
    text = _read_text(cache)
    generator = re.search(r"^CMAKE_GENERATOR:INTERNAL=(.*)$", text, re.M)
    compiler = None
    tools = None
    files = os.path.join(build, "CMakeFiles")
    for name in sorted(os.listdir(files)):
        candidate = os.path.join(files, name, "CMakeCXXCompiler.cmake")
        if os.path.isfile(candidate):
            found = _read_text(candidate)
            match = re.search(r'^set\(CMAKE_CXX_COMPILER_VERSION "([0-9.]+)"\)', found, re.M)
            path = re.search(r'^set\(CMAKE_CXX_COMPILER "([^"]+)"\)', found, re.M)
            if match:
                compiler = match.group(1)
            if path:
                tools = re.search(r"/MSVC/([0-9.]+)/", path.group(1).replace("\\", "/"))
                tools = tools.group(1) if tools else None
    project_text = _read_text(os.path.join(build, project)) if os.path.isfile(os.path.join(build, project)) else ""
    sdk = re.search(r"<WindowsTargetPlatformVersion>([^<]+)</WindowsTargetPlatformVersion>", project_text)
    return {"generator": generator.group(1).strip() if generator else None,
            "cl_version": ".".join(compiler.split(".")[:3]) if compiler else None,
            "msvc_tools": tools,
            "windows_sdk": sdk.group(1) if sdk else None,
            "brepro": "/Brepro" in project_text and "PDBALTPATH" in project_text,
            "pathmap": "/experimental:deterministic" in project_text and "/pathmap:" in project_text}


def check_toolchain(facts, pins, what, pathmap=False):
    """Problems (text) when a build tree's facts differ from the pins (and, with pathmap, when the project
    lacks CORE_FLAGS)."""
    problems = []
    if facts["generator"] != pins["GENERATOR"]:
        problems.append("%s: generator %r, pinned %r" % (what, facts["generator"], pins["GENERATOR"]))
    if facts["cl_version"] != pins["CL_VERSION"]:
        problems.append("%s: cl %s, pinned %s" % (what, facts["cl_version"], pins["CL_VERSION"]))
    if not (facts["msvc_tools"] or "").startswith(pins["VCVARS_VER"] + "."):
        problems.append("%s: MSVC tools %s, pinned %s" % (what, facts["msvc_tools"], pins["VCVARS_VER"]))
    if facts["windows_sdk"] != pins["WINDOWS_SDK"]:
        problems.append("%s: Windows SDK %s, pinned %s" % (what, facts["windows_sdk"], pins["WINDOWS_SDK"]))
    if not facts["brepro"]:
        problems.append("%s: the project was not built with /Brepro and /PDBALTPATH" % what)
    if pathmap and not facts.get("pathmap"):
        problems.append("%s: the project was not built with /experimental:deterministic and /pathmap" % what)
    return problems


def runner_image(pins, environ=None):
    """The CI image ("windows-2022 <image version>") or a plain mark for a local build."""
    environ = os.environ if environ is None else environ
    if environ.get("GITHUB_ACTIONS") == "true" and environ.get("ImageVersion"):
        return "%s %s" % (pins["RUNNER_IMAGE"], environ["ImageVersion"])
    return "local build (not %s)" % pins["RUNNER_IMAGE"]


# ------------------------------------------------------------------ PE files


def pe_facts(data):
    """{machine, dll, exports} of a PE image, or a PackError when it is not one."""
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise PackError("not a PE file (no MZ header)")
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        raise PackError("not a PE file (no PE signature)")
    machine, sections, _, _, _, optsize, characteristics = struct.unpack_from("<HHIIIHH", data, pe + 4)
    opt = pe + 24
    if struct.unpack_from("<H", data, opt)[0] != 0x20B:
        raise PackError("not a PE32+ image")
    table = []
    for index in range(sections):
        base = opt + optsize + 40 * index
        vsize, va, rsize, raw = struct.unpack_from("<IIII", data, base + 8)
        table.append((va, max(vsize, rsize), raw))

    def offset(rva):
        for va, size, raw in table:
            if va <= rva < va + size:
                return raw + rva - va
        raise PackError("RVA 0x%x lies in no section" % rva)

    def cstring(rva):
        start = offset(rva)
        return data[start:data.index(b"\0", start)].decode("ascii", "replace")

    exports = []
    export_rva, export_size = struct.unpack_from("<II", data, opt + 112)
    if export_rva and export_size:
        directory = offset(export_rva)
        # IMAGE_EXPORT_DIRECTORY: NumberOfNames at +24, AddressOfNames at +32
        names = struct.unpack_from("<I", data, directory + 24)[0]
        names_rva = struct.unpack_from("<I", data, directory + 32)[0]
        for index in range(names):
            exports.append(cstring(struct.unpack_from("<I", data, offset(names_rva) + 4 * index)[0]))
    return {"machine": machine, "dll": bool(characteristics & 0x2000), "exports": sorted(exports)}


def check_pe(name, data):
    problems = []
    try:
        facts = pe_facts(data)
    except (PackError, struct.error, ValueError) as error:
        return ["%s: %s" % (name, error)]
    if facts["machine"] != 0x8664:
        problems.append("%s: machine 0x%x, not x64" % (name, facts["machine"]))
    if not facts["dll"]:
        problems.append("%s: not a DLL" % name)
    for export in EXPORTS.get(name, ()):
        if export not in facts["exports"]:
            problems.append("%s: does not export %s" % (name, export))
    return problems


# ------------------------------------------------------------------ machine-path scan


def _strings(data):
    texts = [match.decode("ascii") for match in re.findall(rb"[\x20-\x7e]{4,}", data)]
    texts += [match.decode("utf-16-le") for match in re.findall(rb"(?:[\x20-\x7e]\x00){4,}", data)]
    return texts


def machine_literals(root, out, environ=None):
    """The texts that would identify this machine or build folder if found in a shipped file."""
    environ = os.environ if environ is None else environ
    literals = set()
    for path in (root, out, environ.get("USERPROFILE"), environ.get("GITHUB_WORKSPACE"), environ.get("RUNNER_TEMP")):
        if path and len(path) > 3:
            path = os.path.abspath(path)
            bare = os.path.splitdrive(path)[1]
            for text in (path, bare):
                if len(text) > 3:
                    literals.update({text, text.replace("\\", "/")})
    for name in ("USERNAME", "COMPUTERNAME"):
        value = environ.get(name)
        if value and len(value) >= 4:
            literals.add(value)
    return sorted(literals, key=len, reverse=True)


def scan_text(texts, literals):
    """Hits (text) of machine paths in the given strings."""
    hits = []
    lowered = [literal.lower() for literal in literals]
    for text in texts:
        low = text.lower()
        for literal in lowered:
            if literal in low:
                hits.append("%r holds %r" % (text[:120], literal))
        for match in re.finditer(r"(?<![a-z0-9])[a-z]:[\\/]", low):
            rest = low[match.start():]
            if not rest.startswith(ALLOWED_DRIVE_PATHS):
                hits.append("%r holds a drive path" % text[:120])
                break
        if "\\users\\" in low or "/users/" in low:
            hits.append("%r holds a user folder" % text[:120])
    return hits


def scan_files(files, literals):
    """{name: bytes} -> hits (text)."""
    hits = []
    for name in sorted(files):
        for hit in scan_text(_strings(files[name]), literals):
            hits.append("%s: %s" % (name, hit))
    return hits


# ------------------------------------------------------------------ zips


def _zip_info(name, mode=0o100644):
    info = zipfile.ZipInfo(name, date_time=ZIP_DATE)
    info.create_system = 3
    info.external_attr = (mode & 0xFFFF) << 16
    return info


def make_zip(entries, compression=zipfile.ZIP_STORED, comment=b""):
    """Bytes of a zip of [(name, data, mode)], entries sorted by name, fixed dates and attributes."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data, mode in sorted(entries, key=lambda entry: entry[0]):
            info = _zip_info(name, mode)
            info.compress_type = compression
            archive.writestr(info, data, compress_type=compression,
                             compresslevel=9 if compression == zipfile.ZIP_DEFLATED else None)
        archive.comment = comment
    return buffer.getvalue()


def _git(root, *args):
    result = subprocess.run(["git", "-C", root, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode:
        raise PackError("git %s failed: %s" % (" ".join(args), result.stderr.decode("utf-8", "replace").strip()))
    return result.stdout


def git_tree_entries(root, rev="HEAD"):
    """[(path, mode, data)] of every blob of a commit, with the exact committed bytes."""
    listing = _git(root, "ls-tree", "-r", "-z", rev)
    rows = []
    for entry in listing.split(b"\0"):
        if not entry:
            continue
        meta, path = entry.split(b"\t", 1)
        mode, kind, sha = meta.decode("ascii").split()
        if kind == "blob":
            rows.append((path.decode("utf-8"), int(mode, 8), sha))
    proc = subprocess.Popen(["git", "-C", root, "cat-file", "--batch"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE)
    entries = []
    try:
        for path, mode, sha in rows:
            proc.stdin.write(sha.encode("ascii") + b"\n")
            proc.stdin.flush()
            header = proc.stdout.readline().split()
            if len(header) != 3 or header[0].decode("ascii") != sha:
                raise PackError("git cat-file failed for %s" % path)
            data = proc.stdout.read(int(header[2]))
            proc.stdout.read(1)
            entries.append((path, mode, data))
    finally:
        proc.stdin.close()
        proc.stdout.close()
        proc.wait()
    return entries


def source_zip_bytes(root, version=HOOK_PACK_VERSION, rev="HEAD"):
    """(bytes, commit): the corresponding source, every file of the commit under hook-pack-<n>-source/."""
    commit = _git(root, "rev-parse", "--verify", rev + "^{commit}").decode("ascii").strip()
    prefix = "hook-pack-%d-source/" % version
    modes = {0o100644: 0o100644, 0o100755: 0o100755, 0o120000: 0o120777}
    entries = [(prefix + path, data, modes.get(mode, 0o100644)) for path, mode, data in git_tree_entries(root, commit)]
    comment = ("rbench-hook %s" % commit).encode("ascii")
    return make_zip(entries, zipfile.ZIP_DEFLATED, comment), commit


def working_tree_changes(root):
    """Lines of `git status --porcelain` (tracked and untracked, ignored files left out)."""
    return [line for line in _git(root, "status", "--porcelain").decode("utf-8", "replace").splitlines() if line]


# ------------------------------------------------------------------ build


def abi_of_snapshot(root):
    header = _read_text(os.path.join(root, SOURCES["scripthook-vi"]["path"], "sdk", "include", "shvi", "shvi.h"))
    major = re.search(r"^#define SHVI_ABI_MAJOR (\d+)", header, re.M)
    minor = re.search(r"^#define SHVI_ABI_MINOR (\d+)", header, re.M)
    if not (major and minor):
        raise PackError("cannot read the ABI version from shvi.h")
    return "%s.%s" % (major.group(1), minor.group(1))


def pack_files(root, pack):
    """{name: bytes} of the pack: the three built files from <pack>, NOTICE.md and LICENSES\\ from root."""
    files = {}
    for name in (CORE, PLUGIN, NATIVES):
        path = os.path.join(pack, *name.split("/"))
        if not os.path.isfile(path):
            raise PackError("%s is missing (run build_hook.cmd, build_plugin.cmd and make_natives.py)" % path)
        with open(path, "rb") as handle:
            files[name] = handle.read()
    with open(os.path.join(root, NOTICE), "rb") as handle:
        files[NOTICE] = handle.read()
    licences = os.path.join(root, LICENSES)
    for name in sorted(os.listdir(licences)):
        path = os.path.join(licences, name)
        if os.path.isfile(path):
            with open(path, "rb") as handle:
                files[LICENSES + "/" + name] = handle.read()
    return files


def make_manifest(root, files, natives_summary, toolchain, source_zip):
    return {
        "schema": SCHEMA,
        "version": HOOK_PACK_VERSION,
        "shvi": {"commit": SOURCES["scripthook-vi"]["commit"], "abi": abi_of_snapshot(root), "source": "fork snapshot",
                 "deps": {name: SOURCES[name]["commit"] for name in ("minhook", "imgui", "zycore", "zydis")}},
        "plugin": {"project": PLUGIN_SOURCE["project"], "commit": PLUGIN_SOURCE["commit"], "file": PLUGIN},
        "natives": natives_summary,
        "toolchain": toolchain,
        "files": {name: {"sha256": sha256_bytes(files[name]), "bytes": len(files[name])} for name in sorted(files)},
        "source_zip": source_zip,
    }


def manifest_bytes(manifest):
    return (json.dumps(manifest, indent=2) + "\n").encode("ascii")


def build(root, out, image=None, source_zip=None, allow_dirty=False, environ=None):
    """Make the pack; return the manifest. Raises PackError with every problem found."""
    pins = read_pins(os.path.join(root, "toolchain.env"))
    problems = []
    hook = build_tree_facts(os.path.join(out, "build", "hook"), "shvi_core.vcxproj")
    plugin = build_tree_facts(os.path.join(out, "build", "plugin"), "benchmark_flyover.vcxproj")
    problems += check_toolchain(hook, pins, "hook build", pathmap=True)
    problems += check_toolchain(plugin, pins, "plugin build")

    files = pack_files(root, os.path.join(out, "pack"))
    problems += check_pe(CORE, files[CORE])
    problems += check_pe(PLUGIN, files[PLUGIN])

    table = json.loads(files[NATIVES].decode("ascii"))
    texts = []
    for name in make_natives.PLUGIN_SOURCES:
        texts.append(_read_text(os.path.join(root, make_natives.PLUGIN_DIR, name)))
    required = make_natives.plugin_natives(texts)
    problems += make_natives.check_required(table, required)
    natives_summary = {"file": NATIVES, "entries": len(table.get("natives", {})), "required_present": len(required)}

    for name, (digest, size) in CROSS_CHECK.get(hook["cl_version"], {}).items():
        if (sha256_bytes(files[name]), len(files[name])) != (digest, size):
            problems.append("%s: %s, %d bytes; with cl %s it must be %s, %d bytes" % (
                name, sha256_bytes(files[name]), len(files[name]), hook["cl_version"], digest, size))

    problems += scan_files(files, machine_literals(root, out, environ))

    if source_zip:
        with open(source_zip, "rb") as handle:
            source = handle.read()
    else:
        changes = working_tree_changes(root)
        if changes and not allow_dirty:
            problems.append("the working tree has changes, so HEAD is not the source of this build:\n    "
                            + "\n    ".join(changes[:20]))
        source, _ = source_zip_bytes(root)
    if problems:
        raise PackError("\n  ".join(["the hook pack was not made:"] + problems))

    toolchain = {"runner_image": image or runner_image(pins, environ), "vc_component": pins["VC_COMPONENT"],
                 "vcvars_ver": pins["VCVARS_VER"], "cl_version": hook["cl_version"], "generator": pins["GENERATOR"],
                 "flags": list(FLAGS), "core_flags": list(CORE_FLAGS)}
    manifest = make_manifest(root, files, natives_summary, toolchain,
                             {"name": source_zip_name(), "sha256": sha256_bytes(source)})
    text = manifest_bytes(manifest)
    pack = make_zip([(name, data, 0o100644) for name, data in files.items()] + [(MANIFEST, text, 0o100644)])

    # Mirror the pack folder to the zip's content (a stale file must not linger there).
    pack_dir = os.path.join(out, "pack")
    wanted = set(files) | {MANIFEST}
    for folder, _, names in os.walk(pack_dir):
        for name in names:
            relative = os.path.relpath(os.path.join(folder, name), pack_dir).replace(os.sep, "/")
            if relative not in wanted:
                os.remove(os.path.join(folder, name))
    outputs = {MANIFEST: text, pack_name(): pack, source_zip_name(): source}
    for name, data in files.items():
        target = os.path.join(pack_dir, *name.split("/"))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "wb") as handle:
            handle.write(data)
    with open(os.path.join(pack_dir, MANIFEST), "wb") as handle:
        handle.write(text)
    for name, data in outputs.items():
        with open(os.path.join(out, name), "wb") as handle:
            handle.write(data)
    sums = "".join("%s  %s\n" % (sha256_bytes(outputs[name]), name) for name in sorted(outputs))
    with open(os.path.join(out, SUMS), "wb") as handle:
        handle.write(sums.encode("ascii"))
    return manifest


# ------------------------------------------------------------------ verify and compare


def verify_zip(data, expected=None):
    """Problems (text) of a hook pack zip: every file against its embedded hook-pack.json."""
    problems = []
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        if MANIFEST not in names:
            return ["the zip has no %s" % MANIFEST]
        manifest = json.loads(archive.read(MANIFEST).decode("ascii"))
        if manifest.get("schema") != SCHEMA:
            problems.append("schema %r, expected %r" % (manifest.get("schema"), SCHEMA))
        listed = manifest.get("files", {})
        for name in sorted(listed):
            if name not in names:
                problems.append("%s is listed but not in the zip" % name)
                continue
            content = archive.read(name)
            if sha256_bytes(content) != listed[name].get("sha256") or len(content) != listed[name].get("bytes"):
                problems.append("%s differs from its hook-pack.json entry" % name)
        for name in names:
            if name != MANIFEST and name not in listed:
                problems.append("%s is in the zip but not listed" % name)
        for name in (CORE, manifest.get("plugin", {}).get("file"), manifest.get("natives", {}).get("file")):
            if name not in listed:
                problems.append("hook-pack.json lists no %s" % name)
    if expected is not None and manifest != expected:
        problems.append("the zip's hook-pack.json differs from the given manifest")
    return problems


def compare(out_a, out_b):
    """Differences (text) between two build outputs."""
    differences = []
    for name in (MANIFEST, pack_name(), source_zip_name(), SUMS):
        paths = [os.path.join(out_a, name), os.path.join(out_b, name)]
        missing = [path for path in paths if not os.path.isfile(path)]
        if missing:
            differences.append("missing: " + ", ".join(missing))
            continue
        digests = [sha256_file(path) for path in paths]
        if digests[0] != digests[1]:
            differences.append("%s: %s vs %s" % (name, digests[0], digests[1]))
    if os.path.isfile(os.path.join(out_a, MANIFEST)) and os.path.isfile(os.path.join(out_b, MANIFEST)):
        with open(os.path.join(out_a, MANIFEST), "r", encoding="ascii") as handle:
            files_a = json.load(handle)["files"]
        with open(os.path.join(out_b, MANIFEST), "r", encoding="ascii") as handle:
            files_b = json.load(handle)["files"]
        for name in sorted(set(files_a) | set(files_b)):
            if files_a.get(name) != files_b.get(name):
                differences.append("file %s: %s vs %s" % (name, files_a.get(name), files_b.get(name)))
    return differences


def main(argv=None):
    parser = argparse.ArgumentParser(description="Make, compare and verify the hook pack.")
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("build")
    make.add_argument("--root", default=repo_root())
    make.add_argument("--out")
    make.add_argument("--runner-image")
    make.add_argument("--source-zip")
    make.add_argument("--allow-dirty", action="store_true")
    both = commands.add_parser("compare")
    both.add_argument("out_a")
    both.add_argument("out_b")
    check = commands.add_parser("verify")
    check.add_argument("zip")
    check.add_argument("--manifest")
    commands.add_parser("version")
    args = parser.parse_args(argv)

    if args.command == "version":
        print(HOOK_PACK_VERSION)
        return 0
    if args.command == "compare":
        differences = compare(args.out_a, args.out_b)
        if differences:
            print("make_manifest: the two builds differ:\n  " + "\n  ".join(differences), file=sys.stderr)
            return 1
        print("make_manifest: the two builds are identical (%s, %s, %s, %s)"
              % (MANIFEST, pack_name(), source_zip_name(), SUMS))
        return 0
    if args.command == "verify":
        with open(args.zip, "rb") as handle:
            data = handle.read()
        expected = None
        if args.manifest:
            with open(args.manifest, "r", encoding="ascii") as handle:
                expected = json.load(handle)
        problems = verify_zip(data, expected)
        if problems:
            print("make_manifest: %s does not verify:\n  %s" % (args.zip, "\n  ".join(problems)), file=sys.stderr)
            return 1
        print("make_manifest: %s verifies (sha256 %s)" % (args.zip, sha256_bytes(data)))
        return 0

    root = os.path.abspath(args.root)
    out = os.path.abspath(args.out or os.path.join(root, "out"))
    try:
        manifest = build(root, out, args.runner_image, args.source_zip, args.allow_dirty)
    except (PackError, OSError, ValueError) as error:
        print("make_manifest: %s" % error, file=sys.stderr)
        return 1
    with open(os.path.join(out, SUMS), "r", encoding="ascii") as handle:
        sums = handle.read()
    print("make_manifest: hook pack %d, cl %s, %d files" % (manifest["version"], manifest["toolchain"]["cl_version"],
                                                             len(manifest["files"])))
    for name in (CORE, PLUGIN, NATIVES):
        print("  %-28s %s  %d bytes" % (name, manifest["files"][name]["sha256"], manifest["files"][name]["bytes"]))
    print(sums, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
