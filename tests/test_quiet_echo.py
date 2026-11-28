#!/usr/bin/env python3
"""The mod's VA_ debug lines stay out of the player's console (2026-11-09): va_active.lua sends a
single-string Spring.Echo starting VA_ to Spring.Log at L_DEPRECATED, which BAR's chat drops and the
infolog keeps. Run in real Lua (tools/hud_harness/quiet_echo_test.lua); skipped without Lua 5.4."""
from __future__ import annotations

import os
import re
import unittest

import lua_harness


class QuietEcho(unittest.TestCase):
    def test_va_lines_go_to_the_log_not_the_console(self):
        self.assertIsNone(lua_harness.run("tools/hud_harness/quiet_echo_test.lua"))


class HarnessPathCase(unittest.TestCase):
    def test_lua_fixture_mod_paths_match_the_case_on_disk(self):
        """Windows opens a wrong-case path and Linux does not, so compare the names themselves."""
        bad = []
        for script in sorted((lua_harness.ROOT / "tools" / "hud_harness").glob("*.lua")):
            for path in re.findall(r"""["'](mod/[^"'\r\n]*)["']""", script.read_text(encoding="utf-8")):
                here = lua_harness.ROOT
                for part in path.rstrip("/").split("/"):
                    if not here.is_dir() or part not in os.listdir(here):
                        bad.append(f"{script.name}: {path}")
                        break
                    here = here / part
        self.assertEqual(bad, [])
