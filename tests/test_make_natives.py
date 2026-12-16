# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The rbench contributors
"""Tests of tools/make_natives.py: parsing, table building, the plugin's natives, and the real table
made from the snapshots of this repository. Run alone: python -I tests/test_make_natives.py"""

import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import make_natives  # noqa: E402

BUILD = {"exe": "example.exe", "version": "1.0.0.0", "pe_timestamp": make_natives.PE_TIMESTAMP}
# The real table made from the snapshots: bytes and content are fixed by src/ and native_names.txt.
REAL_TABLE_SHA256 = "b1895b09fc39b1d81edccec579a0bdcc4c33bbd906b65d4089232ad80614f5c2"


def entry(rva, deny=False):
    data = {"rva": "0x%X" % rva, "id": "0x%016X" % (rva * 7), "args": 1, "ret": None}
    if deny:
        data["deny"] = True
    return data


def tables():
    crossmap = {"_about": "constructed", "build": dict(BUILD),
                "natives": {"ALPHA_ONE": entry(0x100), "BETA_TWO": entry(0x200), "CRASH_NOW": entry(0x300, True)}}
    full = {"_about": "constructed", "build": dict(BUILD),
            "natives": {"ALPHA_ONE": entry(0x999), "GAMMA_THREE": entry(0x400), "DELTA_FOUR": entry(0x500),
                        "BAD_ONE": {"rva": "0x1", "args": 0}, "CRASH_NOW": entry(0x300, True)}}
    return crossmap, full


class ReadNames(unittest.TestCase):
    def test_names_in_order_comments_and_blank_lines_skipped(self):
        text = "# SPDX-License-Identifier: GPL-3.0-or-later\n\nGAMMA_THREE\n  DELTA_FOUR  \n# x\nALPHA_ONE\n"
        self.assertEqual(make_natives.read_names(text), ["GAMMA_THREE", "DELTA_FOUR", "ALPHA_ONE"])

    def test_duplicate_refused(self):
        with self.assertRaisesRegex(make_natives.NativesError, "line 2: GAMMA_THREE is listed twice"):
            make_natives.read_names("GAMMA_THREE\nGAMMA_THREE\n")

    def test_bad_name_refused(self):
        with self.assertRaisesRegex(make_natives.NativesError, "line 1"):
            make_natives.read_names("lower_case\n")
        with self.assertRaisesRegex(make_natives.NativesError, "not a native name"):
            make_natives.read_names("TWO WORDS\n")

    def test_empty_list_refused(self):
        with self.assertRaisesRegex(make_natives.NativesError, "lists no names"):
            make_natives.read_names("# only a comment\n")


class PluginNatives(unittest.TestCase):
    def test_calls_found_sorted_and_unique(self):
        texts = ["auto p = N::PLAYER::PLAYER_PED_ID();\nN::CAM::SET_CAM_ROT(c, r);",
                 "if (N::CAM::SET_CAM_ROT(c, r)) {}  // N::lower::not_a_call\n\"N::X::Y\""]
        self.assertEqual(make_natives.plugin_natives(texts), ["PLAYER_PED_ID", "SET_CAM_ROT", "Y"])

    def test_types_and_plain_names_are_not_calls(self):
        self.assertEqual(make_natives.plugin_natives(["N::Vec3 v; required = {\"ALPHA_ONE\"};"]), [])


class BuildTable(unittest.TestCase):
    def test_adds_missing_names_in_list_order_keeps_crossmap_entries(self):
        crossmap, full = tables()
        table, added = make_natives.build_table(crossmap, full, ["DELTA_FOUR", "ALPHA_ONE", "GAMMA_THREE"])
        self.assertEqual(added, ["DELTA_FOUR", "GAMMA_THREE"])
        self.assertEqual(list(table["natives"]),
                         ["ALPHA_ONE", "BETA_TWO", "CRASH_NOW", "DELTA_FOUR", "GAMMA_THREE"])
        # the crossmap's own entry wins over the full table's
        self.assertEqual(table["natives"]["ALPHA_ONE"]["rva"], "0x100")
        self.assertEqual(table["natives"]["GAMMA_THREE"], full["natives"]["GAMMA_THREE"])
        self.assertEqual(table["_about"], "constructed")
        # the inputs are not changed
        self.assertNotIn("DELTA_FOUR", crossmap["natives"])

    def test_unknown_name_refused(self):
        crossmap, full = tables()
        with self.assertRaisesRegex(make_natives.NativesError, "NOT_THERE is in native_names.txt but not in"):
            make_natives.build_table(crossmap, full, ["NOT_THERE"])

    def test_entry_without_id_refused(self):
        crossmap, full = tables()
        with self.assertRaisesRegex(make_natives.NativesError, "BAD_ONE .* has no id"):
            make_natives.build_table(crossmap, full, ["BAD_ONE"])

    def test_other_build_refused(self):
        crossmap, full = tables()
        full["build"]["pe_timestamp"] = 1
        with self.assertRaisesRegex(make_natives.NativesError, "not the table of build"):
            make_natives.build_table(crossmap, full, ["GAMMA_THREE"])
        with self.assertRaisesRegex(make_natives.NativesError, "no \"natives\" object"):
            make_natives.build_table({"build": dict(BUILD)}, tables()[1], [])


class CheckRequired(unittest.TestCase):
    def test_missing_and_denied_named(self):
        crossmap, _ = tables()
        problems = make_natives.check_required(crossmap, ["ALPHA_ONE", "CRASH_NOW", "ZETA"])
        self.assertEqual(problems, ["CRASH_NOW: the plugin calls it, the table denies it",
                                    "ZETA: the plugin calls it, the table lacks it"])

    def test_complete_table_has_no_problems(self):
        crossmap, _ = tables()
        self.assertEqual(make_natives.check_required(crossmap, ["ALPHA_ONE", "BETA_TWO"]), [])


class Render(unittest.TestCase):
    def test_bytes_are_ascii_lf_indented_with_final_newline(self):
        crossmap, _ = tables()
        crossmap["_about"] = "café"
        data = make_natives.render(crossmap)
        self.assertTrue(data.endswith(b"}\n"))
        self.assertNotIn(b"\r", data)
        self.assertIn(b'\n  "natives": {\n    "ALPHA_ONE"', data)
        self.assertIn(b"caf\\u00e9", data)
        self.assertEqual(json.loads(data.decode("ascii")), crossmap)
        self.assertEqual(make_natives.render(crossmap), data)


class MakeFromThisRepository(unittest.TestCase):
    """The table made from src/ and native_names.txt (no build needed)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_real_table_has_81_entries_and_all_39_plugin_natives(self):
        out = os.path.join(self.tmp.name, "natives", "1794606036.json")
        summary = make_natives.make(ROOT, out)
        self.assertEqual((summary["base"], summary["added"], summary["entries"]), (43, 38, 81))
        self.assertEqual((summary["required"], summary["required_present"]), (39, 39))
        with open(out, "rb") as handle:
            data = handle.read()
        self.assertEqual(hashlib.sha256(data).hexdigest(), summary["sha256"])
        self.assertEqual(summary["sha256"], REAL_TABLE_SHA256)
        table = json.loads(data.decode("ascii"))
        self.assertEqual(table["build"]["pe_timestamp"], 1794606036)
        names = list(table["natives"])
        with open(os.path.join(ROOT, make_natives.NAMES), encoding="utf-8") as handle:
            listed = make_natives.read_names(handle.read())
        self.assertEqual(len(listed), 45)
        self.assertTrue(set(listed) <= set(names))
        # denied natives of the crossmap stay denied; the plugin uses none of them
        denied = sorted(name for name, value in table["natives"].items() if value.get("deny"))
        self.assertEqual(len(denied), 2)

    def test_plugin_calls_exactly_39_natives(self):
        texts = []
        for name in make_natives.PLUGIN_SOURCES:
            with open(os.path.join(ROOT, make_natives.PLUGIN_DIR, name), encoding="utf-8") as handle:
                texts.append(handle.read())
        found = make_natives.plugin_natives(texts)
        self.assertEqual(len(found), 39)
        for name in ("SET_FOCUS_POS_AND_VEL", "START_PLAYER_TELEPORT", "CREATE_CAMERA_WITH_PARAMS", "CLEAR_FOCUS"):
            self.assertIn(name, found)

    def test_main_writes_the_table_and_reports(self):
        out = os.path.join(self.tmp.name, "t.json")
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            self.assertEqual(make_natives.main(["--root", ROOT, "--out", out]), 0)
        self.assertIn("= 81 entries", stdout.getvalue())
        self.assertTrue(os.path.isfile(out))

    def test_main_fails_with_a_message_when_a_name_is_unknown(self):
        root = os.path.join(self.tmp.name, "root")
        crossmap, full = tables()
        for relative, data in ((make_natives.CROSSMAP, crossmap), (make_natives.FULL_TABLE, full)):
            path = os.path.join(root, *relative.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(data, handle)
        with open(os.path.join(root, make_natives.NAMES), "w", encoding="utf-8") as handle:
            handle.write("NOT_THERE\n")
        os.makedirs(os.path.join(root, make_natives.PLUGIN_DIR))
        for name in make_natives.PLUGIN_SOURCES:
            with open(os.path.join(root, make_natives.PLUGIN_DIR, name), "w", encoding="utf-8") as handle:
                handle.write("N::A::ALPHA_ONE();\n")
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            self.assertEqual(make_natives.main(["--root", root, "--out", os.path.join(root, "o.json")]), 1)
        self.assertIn("NOT_THERE", stderr.getvalue())
        self.assertFalse(os.path.exists(os.path.join(root, "o.json")))


if __name__ == "__main__":
    unittest.main()
