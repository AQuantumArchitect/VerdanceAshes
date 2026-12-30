"""RESET must offer the same first drop as the campaign hub."""
import importlib.util
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from verdance.campaign import opening_sortie_order
from verdance.campaign.engine import default_v1_state

PLAYER = Path(__file__).resolve().parents[1] / "scripts" / "player"
FIELDS = ("mapId", "deploymentZoneId", "extractionZoneId", "targetZoneId", "deployAces")


def _check_opener(reason, **override):
    spec = importlib.util.spec_from_file_location("reset_campaign_hub", PLAYER / "reset_campaign_hub.py")
    reset = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reset)
    with TemporaryDirectory() as tmp, patch.object(sys, "path", sys.path.copy()):
        ws = Path(tmp)
        state = default_v1_state()
        expected = opening_sortie_order(state, ws)
        if override:
            with patch("verdance.campaign.opening_sortie_order", **override) as mocked:
                reset.seed_opener_intent(ws, state)
                mocked.assert_called_once_with(state, ws)
        else:
            reset.seed_opener_intent(ws, state)
        for name in ("next_mission_intent.json", "next_sortie_order.json"):
            packet = json.loads((ws / "outbox" / name).read_text(encoding="utf-8"))
            for field in FIELDS:
                assert packet[field] == expected[field], (name, field, packet[field], expected[field])
            if name == "next_mission_intent.json":
                assert packet["seedReason"] == "campaign_reset_opener_" + reason


def test_reset_opener_matches_opening_sortie_order():
    _check_opener("canonical")


def test_reset_opener_fallback_is_nw_bastion():
    _check_opener("fallback", side_effect=RuntimeError("opening order unavailable"))


def test_reset_opener_defaults_match_opening_sortie_order():
    _check_opener("canonical", return_value={"mapId": "greenest_fields"})


def test_reset_summary_has_no_stale_opener_text():
    script = (PLAYER / "reset_campaign.ps1").read_text(encoding="utf-8").lower()
    for stale in ("gf_ne_plateau", "fatboy", "broker", "punch / streams", "fusion vault"):
        assert stale not in script, stale
    summary = script.split("reset done.")[-1]
    for phrase in ("northwest bastion", "start road", "greenest fields", "company", "hub",
                   "mercenary store", "drop window"):
        assert phrase in summary, phrase
