#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The rbench contributors
"""Make the hook pack's native table, natives/1794606036.json.

The table is made the way VIrage's prepare_tools.py makes it (VIrage 53730c25): start from
ScriptHook VI's crossmap of the game build (crossmap/gta6_xbox_1.0.2.1.json in the snapshot) and add,
in the order of native_names.txt, every name the crossmap lacks, copied unchanged from the NativeDB
table of the same build (nativedb/db/1794606036/native_table_full.json). The NativeDB data is
CC BY 4.0; this table is an adapted subset of it, reformatted (NOTICE.md).

It then checks that every native the flyover plugin calls (each N::<NAMESPACE>::<NAME> in the
sources of src/virage-plugin) is in the table and not denied, and writes the table as JSON with
two-space indentation, LF line ends and a final newline, so the bytes are the same on every system.

usage: python -I tools/make_natives.py [--root DIR] [--out FILE]
  --root  the repository (default: the parent of this script's folder)
  --out   the table to write (default: <root>/out/pack/natives/1794606036.json)
Exit code 0 when the table is complete, 1 otherwise. Standard library only.
"""

import argparse
import copy
import hashlib
import json
import os
import re
import sys

PE_TIMESTAMP = 1794606036
TABLE_NAME = "natives/%d.json" % PE_TIMESTAMP
CROSSMAP = "src/scripthook-vi/crossmap/gta6_xbox_1.0.2.1.json"
FULL_TABLE = "src/scripthook-vi/nativedb/db/%d/native_table_full.json" % PE_TIMESTAMP
NAMES = "native_names.txt"
PLUGIN_DIR = "src/virage-plugin"
PLUGIN_SOURCES = ("benchmark_flyover.cpp", "benchmark_scene.hpp", "benchmark_route.hpp")
NAME_RE = re.compile(r"^[A-Z_][A-Z0-9_]*$")
CALL_RE = re.compile(r"\bN::[A-Z][A-Z0-9_]*::([A-Z_][A-Z0-9_]*)\b")
ENTRY_KEYS = ("rva", "id", "args")


class NativesError(Exception):
    """The inputs cannot give a complete table; the message says why."""


def repo_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read_names(text):
    """The names of native_names.txt, in order: one per line, # starts a comment line."""
    names = []
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if not NAME_RE.match(line):
            raise NativesError("%s line %d: %r is not a native name" % (NAMES, number, line))
        if line in names:
            raise NativesError("%s line %d: %s is listed twice" % (NAMES, number, line))
        names.append(line)
    if not names:
        raise NativesError("%s lists no names" % NAMES)
    return names


def plugin_natives(texts):
    """The sorted names of the natives the plugin calls: every N::<NAMESPACE>::<NAME> in its sources."""
    found = set()
    for text in texts:
        found.update(CALL_RE.findall(text))
    return sorted(found)


def _natives(table, what):
    if not isinstance(table, dict) or not isinstance(table.get("natives"), dict):
        raise NativesError("%s has no \"natives\" object" % what)
    build = table.get("build")
    if not isinstance(build, dict) or build.get("pe_timestamp") != PE_TIMESTAMP:
        raise NativesError("%s is not the table of build %d" % (what, PE_TIMESTAMP))
    return table["natives"]


def build_table(crossmap, full, names):
    """(table, added): the crossmap plus every listed name it lacks, copied from the full table."""
    table = copy.deepcopy(crossmap)
    base = _natives(table, CROSSMAP)
    extended = _natives(full, FULL_TABLE)
    added = []
    for name in names:
        if name in base:
            continue
        entry = extended.get(name)
        if not isinstance(entry, dict):
            raise NativesError("%s is in %s but not in %s" % (name, NAMES, FULL_TABLE))
        missing = [key for key in ENTRY_KEYS if key not in entry]
        if missing:
            raise NativesError("%s in %s has no %s" % (name, FULL_TABLE, ", ".join(missing)))
        base[name] = copy.deepcopy(entry)
        added.append(name)
    return table, added


def check_required(table, required):
    """Problems (text) with the plugin's natives in the table: missing or denied. Empty when fine."""
    natives = table["natives"]
    problems = []
    for name in required:
        entry = natives.get(name)
        if entry is None:
            problems.append("%s: the plugin calls it, the table lacks it" % name)
        elif entry.get("deny"):
            problems.append("%s: the plugin calls it, the table denies it" % name)
    return problems


def render(table):
    """The table's bytes: JSON, two-space indent, ASCII, LF, final newline (as VIrage, but LF)."""
    return (json.dumps(table, indent=2) + "\n").encode("ascii")


def _read_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def make(root, out):
    """Write the table to out; return a summary dict. Raises NativesError."""
    with open(os.path.join(root, NAMES), "r", encoding="utf-8") as handle:
        names = read_names(handle.read())
    crossmap = _read_json(os.path.join(root, CROSSMAP))
    full = _read_json(os.path.join(root, FULL_TABLE))
    texts = []
    for name in PLUGIN_SOURCES:
        with open(os.path.join(root, PLUGIN_DIR, name), "r", encoding="utf-8") as handle:
            texts.append(handle.read())
    required = plugin_natives(texts)
    if not required:
        raise NativesError("found no N::<NAMESPACE>::<NAME> call in %s" % PLUGIN_DIR)
    table, added = build_table(crossmap, full, names)
    problems = check_required(table, required)
    if problems:
        raise NativesError("the table does not serve the plugin:\n  " + "\n  ".join(problems))
    data = render(table)
    folder = os.path.dirname(out)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(out, "wb") as handle:
        handle.write(data)
    return {"file": TABLE_NAME, "base": len(crossmap["natives"]), "added": len(added),
            "entries": len(table["natives"]), "required": len(required),
            "required_present": len(required), "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Make the hook pack's native table.")
    parser.add_argument("--root", default=repo_root())
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    root = os.path.abspath(args.root)
    out = args.out or os.path.join(root, "out", "pack", *TABLE_NAME.split("/"))
    try:
        summary = make(root, out)
    except (NativesError, OSError, ValueError) as error:
        print("make_natives: %s" % error, file=sys.stderr)
        return 1
    print("make_natives: crossmap %(base)d + added %(added)d = %(entries)d entries; the plugin's "
          "%(required)d natives are present and allowed; %(bytes)d bytes, sha256 %(sha256)s" % summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
