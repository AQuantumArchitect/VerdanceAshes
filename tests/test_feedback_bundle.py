"""Public feedback bundles carry playtest diagnostics with machine paths removed."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path, PureWindowsPath
from unittest.mock import patch
from zipfile import ZipFile

from verdance_kernel import feedback
from verdance_kernel.api import CampaignKernel


class FeedbackBundleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve() / "profile-fixture"
        self.workspace = self.home / "Verdance Workspace"
        self.bar = self.home / "BAR Data"
        self.bar.mkdir(parents=True)
        self.kernel = CampaignKernel(self.workspace)
        self.banned = ("truth.latest.json", "divergence.latest.json", "intel.fixture.latest.json")
        self.drive_profile = PureWindowsPath("D:/", "Users", "drive-fixturé")
        self.share_profile = PureWindowsPath("//server-fixture/home", "share-fixture name")

    def write(self, path, text, *, stamp=None):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8") if isinstance(text, str) else text)
        if stamp is not None:
            os.utime(path, (stamp, stamp))

    def bundle(self, notes=None):
        with patch.object(Path, "home", return_value=self.home):
            report = self.kernel.feedback_bundle({"notes": notes})
        self.assertTrue(report["ok"], report)
        with ZipFile(report["path"]) as archive:
            members = {name: archive.read(name).decode("utf-8") for name in archive.namelist()}
        self.assertEqual(list(members), report["included"])
        return report, members

    def fixture_bundle(self):
        state_path = self.workspace / "state" / "campaign_state.json"
        log_line = (
            f'Workspace "{self.workspace}", BAR "{self.bar.as_posix()}", '
            f'Home "{self.home}", drive "{self.drive_profile / "cache"}", '
            f'share "{self.share_profile / "map.sdz"}", hero Vane\n'
        )
        workspace_files = {
            "state/campaign_state.json": {"path": str(state_path)},
            "state/profile.json": {"unlocked": ["anvil"], "path": str(self.home)},
            "state/belief/verdance.engine.pkl.seen.json": {
                "seen_faction": {"ridge": "armada"}, "path": str(self.workspace),
            },
            "app/showoff/hub_state.json": {"path": str(self.home / "cache")},
            "outbox/readings.latest.json": {"generatedFrom": {"statePath": str(state_path)}},
            "outbox/intel.latest.json": {"path": str(self.bar / "maps")},
            "outbox/advance_report.v1.json": {"errors": [str(self.drive_profile / "error.txt")]},
            "outbox/next_mission_intent.json": {"path": str(self.share_profile / "intent.json")},
            "inbox/latest_va_result.json": {"path": str(self.workspace / "inbox"), "hero": "Vane"},
            "verdance_config.json": {"barDataRoot": str(self.bar), "path": str(self.workspace)},
            **{f"outbox/{name}": {"path": str(state_path)} for name in self.banned},
        }
        for name, value in workspace_files.items():
            self.write(self.workspace / name, json.dumps(value))
        self.write(self.workspace / "VERSION", log_line)
        self.write(self.workspace / "logs/play_20260202_000000.txt", "older play", stamp=10)
        self.write(self.workspace / "logs/play_20260201_000000.txt", log_line, stamp=20)
        self.write(self.bar / "infolog.txt", "older BAR", stamp=10)
        self.write(self.bar / "infolog_01.txt", "\ufeff" + log_line, stamp=20)
        return self.bundle(log_line)

    def test_redacts_all_members_and_includes_only_player_visible_diagnostics(self):
        report, members = self.fixture_bundle()
        self.assertEqual(set(members), {
            "notes.txt", "VERSION", "verdance_config.json",
            "state/campaign_state.json", "app/showoff/hub_state.json", "inbox/latest_va_result.json",
            "state/profile.json", "state/belief/verdance.engine.pkl.seen.json",
            "outbox/advance_report.v1.json", "outbox/next_mission_intent.json",
            "outbox/intel.latest.json", "outbox/readings.latest.json",
            "logs/play_20260201_000000.txt", "bar/infolog_01.txt",
        })
        self.assertCountEqual(report["skipped"], self.banned)
        for name, text in members.items():
            with self.subTest(name=name):
                for fragment in (self.home.name, self.drive_profile.name, "drive-fixtur",
                                 self.share_profile.name, "server-fixture"):
                    self.assertNotIn(fragment, text)
                self.assertIn("<", text)
        for name in ("notes.txt", "VERSION", "logs/play_20260201_000000.txt", "bar/infolog_01.txt"):
            for placeholder in ("<workspace>", "<bar>", "<home>"):
                self.assertIn(placeholder, members[name])
            self.assertIn("Vane", members[name])
        self.assertEqual(json.loads(members["verdance_config.json"])["barDataRoot"], "<bar>")
        self.assertEqual(json.loads(members["outbox/readings.latest.json"])["generatedFrom"]["statePath"]
                         .replace("\\", "/"), "<workspace>/state/campaign_state.json")
        self.assertEqual(json.loads(members["inbox/latest_va_result.json"])["hero"], "Vane")
        self.assertEqual(json.loads(members["state/profile.json"]),
                         {"unlocked": ["anvil"], "path": "<home>"})
        self.assertEqual(json.loads(members["state/belief/verdance.engine.pkl.seen.json"]),
                         {"seen_faction": {"ridge": "armada"}, "path": "<workspace>"})

    def test_bundle_excludes_pickles_and_faction_minds(self):
        belief = self.workspace / "state/belief"
        for name in ("armada.engine.pkl.seen.json", "verdance.engine.pkl", "armada.engine.pkl",
                     "jobs/pending.json"):
            self.write(belief / name, "{}")
        _, members = self.fixture_bundle()
        self.assertEqual({name for name in members if name.startswith("state/belief/")},
                         {"state/belief/verdance.engine.pkl.seen.json"})

    def test_limits_files_and_redacts_the_complete_lines_in_the_infolog_tail(self):
        self.write(self.workspace / "verdance_config.json", json.dumps({"barDataRoot": str(self.bar)}))
        self.write(self.workspace / "outbox/binary.latest.json", b"\x00\x01")
        self.write(self.workspace / "outbox/large.latest.json", b" " * 257)
        self.write(self.workspace / "logs/play_20260201_000000.txt", b"invalid \xff")
        tail = f"BAR crash at {self.bar / 'engine'}\n"
        cap = len(tail.encode("utf-8")) + 10
        self.write(self.bar / "infolog.txt", "discard\n" + "a" * cap + "partial-line\n" + tail)
        with patch.multiple(feedback, MAX_MEMBER_BYTES=256, MAX_INFOLOG_BYTES=cap):
            report, members = self.bundle()
        self.assertEqual(set(members), {"notes.txt", "verdance_config.json", "bar/infolog.txt"})
        self.assertEqual(members["bar/infolog.txt"].replace("\\", "/"), "BAR crash at <bar>/engine\n")
        self.assertEqual(members["notes.txt"], "(no notes)\n")
        self.assertCountEqual(report["skipped"], [
            "outbox/binary.latest.json (binary or invalid UTF-8)",
            "outbox/large.latest.json (oversized)",
            "logs/play_20260201_000000.txt (binary or invalid UTF-8)",
        ])

    def test_missing_bar_does_not_prevent_redacting_its_configured_path(self):
        old_root = PureWindowsPath("Q:/", "Games", "BAR Data")
        self.write(self.workspace / "verdance_config.json", json.dumps({"barDataRoot": str(old_root)}))
        notes = f'{old_root.as_posix().lower()}/engine "{self.drive_profile.as_posix().upper()}/map"'
        with patch.object(feedback, "bar_config", side_effect=RuntimeError):
            report, members = self.bundle(notes)
        self.assertEqual(members["notes.txt"], '<bar>/engine "<home>/map"\n')
        self.assertEqual(json.loads(members["verdance_config.json"])["barDataRoot"], "<bar>")
        self.assertEqual(report["skipped"], ["infolog (RuntimeError)"])
