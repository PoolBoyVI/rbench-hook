#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The rbench contributors
"""Make the plugin sources that build_plugin.cmd compiles: VIrage's files of src/virage-plugin with every
patches/*.patch applied, in the order of their names. The snapshot itself stays upstream's, byte for byte.

    python -I tools/patch_plugin.py <target folder>

The target folder is made anew. A patch is a unified diff with paths below src/virage-plugin/. It has to fit
exactly, at the line numbers it names and with every context line equal: nothing is searched for or skipped,
so a patch that no longer fits stops the build. Standard library only."""

import os
import re
import shutil
import sys

PLUGIN_DIR = "src/virage-plugin"
PATCH_DIR = "patches"
HUNK_RE = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


class PatchError(Exception):
    """A patch does not fit; the message says which and where."""


def patch_names(root):
    return sorted(name for name in os.listdir(os.path.join(root, PATCH_DIR)) if name.endswith(".patch"))


def _header_path(line, mark, side, where):
    """The file name of a '--- a/...' or '+++ b/...' line."""
    start = mark + " " + side + "/" + PLUGIN_DIR + "/"
    name = line[len(start):].split("\t")[0]
    if not line.startswith(start) or not name or "/" in name or "\\" in name:
        raise PatchError("%s: expected '%s<file>', found '%s'" % (where, start, line))
    return name


def read_patch(text, where):
    """[(file name, [(first old line, [(kind, line)])])] of a unified diff; kind is ' ', '-' or '+'."""
    lines, changes, at = text.splitlines(), [], 0
    while at < len(lines):
        if not lines[at].startswith("--- "):
            if lines[at].startswith("@@"):
                raise PatchError("%s: line %d: a hunk without its file" % (where, at + 1))
            at += 1  # the words before a diff
            continue
        name = _header_path(lines[at], "---", "a", where)
        if at + 1 >= len(lines) or _header_path(lines[at + 1], "+++", "b", where) != name:
            raise PatchError("%s: %s: a patch may only change a file, not add, remove or rename one" % (where, name))
        at, hunks = at + 2, []
        while at < len(lines) and lines[at].startswith("@@"):
            match = HUNK_RE.match(lines[at])
            if not match:
                raise PatchError("%s: line %d: not a hunk header" % (where, at + 1))
            first, old, new = int(match[1]), int(match[2] or 1), int(match[4] or 1)
            at, body = at + 1, []
            while old > 0 or new > 0:
                kind = lines[at][:1] if at < len(lines) else ""
                if kind not in (" ", "-", "+") or not kind:
                    raise PatchError("%s: line %d: the hunk ends too early" % (where, at + 1))
                body.append((kind, lines[at][1:]))
                old -= kind != "+"
                new -= kind != "-"
                at += 1
            if old or new:
                raise PatchError("%s: line %d: the hunk is longer than its header says" % (where, at))
            hunks.append((first, body))
        if not hunks:
            raise PatchError("%s: %s: no hunk" % (where, name))
        changes.append((name, hunks))
    if not changes:
        raise PatchError("%s: holds no change" % where)
    return changes


def apply_hunks(data, hunks, where):
    """The bytes of a file with the hunks applied; each changed line gets the line end of the file."""
    text = data.decode("utf-8")
    end = "\r\n" if "\r\n" in text else "\n"
    lines, out, done = text.replace("\r\n", "\n").split("\n"), [], 0
    for first, body in hunks:
        if first - 1 < done:
            raise PatchError("%s: the hunks overlap or are out of order" % where)
        out += lines[done:first - 1]
        done = first - 1
        for kind, line in body:
            if kind == "+":
                out.append(line)
                continue
            if done >= len(lines) or lines[done] != line:
                raise PatchError("%s: line %d is not what the patch expects" % (where, done + 1))
            if kind == " ":
                out.append(line)
            done += 1
    return end.join(out + lines[done:]).encode("utf-8")


def make_sources(root, target):
    """Write the patched sources to <target>; return the names of the patches applied."""
    source = os.path.join(root, *PLUGIN_DIR.split("/"))
    files = {}
    for name in sorted(os.listdir(source)):
        if name.endswith((".cpp", ".hpp")):
            with open(os.path.join(source, name), "rb") as handle:
                files[name] = handle.read()
    names = patch_names(root)
    for patch in names:
        with open(os.path.join(root, PATCH_DIR, patch), "rb") as handle:
            text = handle.read().decode("utf-8")
        for name, hunks in read_patch(text, patch):
            if name not in files:
                raise PatchError("%s: %s has no file %s" % (patch, PLUGIN_DIR, name))
            files[name] = apply_hunks(files[name], hunks, "%s: %s" % (patch, name))
    if os.path.isdir(target):
        shutil.rmtree(target)
    os.makedirs(target)
    for name, data in files.items():
        with open(os.path.join(target, name), "wb") as handle:
            handle.write(data)
    return names


def main(argv):
    if len(argv) != 1:
        print("usage: patch_plugin.py <target folder>", file=sys.stderr)
        return 2
    try:
        names = make_sources(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), argv[0])
    except (PatchError, OSError, UnicodeDecodeError) as error:
        print("patch_plugin: %s" % error, file=sys.stderr)
        return 1
    print("patch_plugin: applied %s" % (", ".join(names) or "no patch"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
