"""The end of a campaign in the hub (#73): hub.epilogue names the finale won, the roll call and the
heroes unlocked for the next campaign, and Ketha's last line follows the finale. Synthetic states only."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from verdance.campaign.voice import load_ketha_voice  # noqa: E402
from verdance.hub.build_hub_state import build_epilogue, epilogue_line  # noqa: E402


def _ace(hid: str, name: str, status: str) -> dict:
    return {"id": hid, "name": name, "status": status}


def _done_state(**complete) -> dict:
    return {
        "campaignId": "verdance_ashes",
        "missionNumber": 12,
        "company": {"sealed": True, "core": ["ketha"], "band": ["vane", "brakhov"], "joinedLater": ["odessa"]},
        "history": [{"mapId": "greenest_fields"}] * 11,
        "campaignComplete": {"missionNumber": 11, "finaleKind": "overthrow", "pathSignal": "A", **complete},
    }


ACES = [_ace("ketha", "Ketha", "active"), _ace("vane", "Vane", "wounded"),
        _ace("brakhov", "Brakhov", "dead"), _ace("odessa", "Odessa", "active"),
        _ace("rusk", "Rusk", "active")]   # rusk is on the roster but not in the company


class CampaignEpilogueTests(unittest.TestCase):
    def test_epilogue_names_finale_and_roll_call(self):
        ep = build_epilogue(_done_state(), ACES)
        self.assertEqual(ep["finaleKind"], "overthrow")
        self.assertEqual(ep["finaleTitle"], "The Overthrow")
        self.assertEqual(ep["missionNumber"], 11)
        self.assertEqual(ep["sorties"], 11)
        self.assertEqual([h["id"] for h in ep["survivors"]], ["ketha", "vane", "odessa"])
        self.assertEqual(ep["fallen"], [{"id": "brakhov", "name": "Brakhov", "status": "dead"}])
        self.assertEqual(ep["unlocked"], [])
        # Ketha's line is the finale's own, not the old hardcoded sentence
        voice = load_ketha_voice(ROOT)
        self.assertIn(ep["ketha"], voice["pools"]["debrief.campaign_complete.overthrow"])
        self.assertEqual(ep["ketha"], epilogue_line(_done_state()))

    def test_epilogue_lists_unlocked_heroes(self):
        ep = build_epilogue(_done_state(unlocked=["odessa"], finaleKind="spire_jump"), ACES)
        self.assertEqual(ep["unlocked"], [{"id": "odessa", "name": "Odessa"}])
        self.assertEqual(ep["finaleTitle"], "The Spire Jump")
        self.assertEqual(len(ep["fallen"]), 1)
        # a hero not on the aces list still gets a display name from the crew packs
        ep = build_epilogue(_done_state(unlocked=["cauter"]), ACES)
        self.assertEqual(ep["unlocked"][0]["id"], "cauter")
        self.assertTrue(ep["unlocked"][0]["name"])

    def test_ketha_line_falls_back_to_campaign_complete_pool(self):
        voice = load_ketha_voice(ROOT)
        for kind in ("overthrow", "sovereignty", "spire_jump"):
            self.assertIn(epilogue_line(_done_state(finaleKind=kind)),
                          voice["pools"][f"debrief.campaign_complete.{kind}"])
        self.assertIn(epilogue_line(_done_state(finaleKind=None)), voice["pools"]["debrief.campaign_complete"])
        self.assertIn(epilogue_line(_done_state(finaleKind="unknown")), voice["pools"]["debrief.campaign_complete"])

    def test_no_epilogue_before_completion(self):
        state = _done_state()
        state.pop("campaignComplete")
        self.assertIsNone(build_epilogue(state, ACES))
        state["campaignComplete"] = None
        self.assertIsNone(build_epilogue(state, ACES))


if __name__ == "__main__":
    unittest.main()
