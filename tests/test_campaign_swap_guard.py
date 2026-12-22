"""A live field owns its campaign, and a result belongs to its mission."""
import copy
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from verdance.campaign.engine import default_v1_state, process_result
from verdance.hub.apply_result_to_hub import last_result_payload
from verdance.hub.build_hub_state import _with_manifest
from verdance_kernel import CampaignKernel, sortie


def _process(state, result):
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp, \
            patch("verdance.belief.homecoming.fold_homecoming", return_value={}):
        ws = Path(tmp)
        shutil.copytree(ROOT / "data" / "story", ws / "data" / "story")
        return process_result(state, result, None, ws)[:2]


def test_load_refused_while_bar_running():
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        ws = Path(tmp)
        kernel = CampaignKernel(ws)
        live = ws / "state" / "campaign_state.json"
        live.parent.mkdir(exist_ok=True)
        live.write_bytes(b'{"missionNumber": 1}')
        assert kernel.save_campaign(slot="earlier")["ok"]
        belief = live.parent / "belief" / "verdance.engine.pkl"
        belief.parent.mkdir(exist_ok=True)
        belief.write_bytes(b"current belief")
        live.write_bytes(b'{"missionNumber": 5}')
        backups = live.parent / "backups"
        before = set(backups.rglob("*"))
        with patch.object(sortie, "spring_running", return_value=True):
            reply = kernel.load_campaign(slot="earlier", confirm="YES")
        assert reply["ok"] is False and "close" in reply["error"]
        assert live.read_bytes() == b'{"missionNumber": 5}'
        assert belief.read_bytes() == b"current belief"
        assert set(backups.rglob("*")) == before


def test_reset_refused_while_field_loaded():
    kernel = CampaignKernel(ROOT)
    kernel._hot = {"pid": 123, "dropped": False}
    with patch.object(sortie, "spring_running", return_value=False), \
            patch.object(sortie, "pid_alive", return_value=True) as alive, \
            patch("verdance_kernel.api.run_ps1", side_effect=AssertionError("reset ran")) as reset:
        reply = kernel.reset_campaign(confirm="YES")
        assert reply["ok"] is False and "close" in reply["error"]
        alive.assert_called_once_with(123)
        reset.assert_not_called()


def test_reset_allowed_when_field_has_closed():
    kernel = CampaignKernel(ROOT)
    kernel._hot = {"pid": 123, "dropped": False}
    with patch.object(sortie, "spring_running", return_value=False), \
            patch.object(sortie, "pid_alive", return_value=False), \
            patch("verdance_kernel.api.run_ps1", return_value={"ok": True}) as reset, \
            patch.object(kernel, "get_hub_surface", return_value={}):
        assert kernel.reset_campaign(confirm="YES")["ok"]
        reset.assert_called_once()


def test_result_from_another_mission_is_refused():
    state = default_v1_state()
    state["roster"] = {"heroes": [{"heroId": "vane", "lastSortieXpGain": 12}]}
    before = copy.deepcopy(state)
    after, report = _process(state, {"status": "victory", "missionNumber": 5})
    assert report["processed"] is False and report["reason"] == "mission_mismatch"
    assert after == state == before
    assert after["missionNumber"] == 1
    assert report["credit"]["applyState"] is False
    card = report["debrief"]
    assert "5" in card["headline"] and "1" in card["headline"]
    assert card["xpTier"] == "none" and not card["zoneFlip"]
    last = last_result_payload(after, {"advanceReport": report}, {})
    assert last["chips"] == [] and last["tokens"] == []
    with patch("verdance.hub.build_hub_state.hub_belief.last_manifest", return_value={"kind": "wiped"}):
        assert "manifest" not in _with_manifest(last, after)


def test_duplicate_takes_precedence_over_mission_mismatch():
    result = {"status": "victory", "missionNumber": 1}
    state, first = _process(default_v1_state(), result)
    assert first["processed"] and state["missionNumber"] == 2
    _, replay = _process(state, result)
    assert replay["processed"] is False and replay["reason"] == "duplicate"
    _, late = _process(state, dict(result, frame=1234, resultKey="other|va_001|1|ch1|victory|f1234"))
    assert late["processed"] is False and late["reason"] == "mission_mismatch"


def test_result_without_mission_number_still_applies():
    for result in ({"status": "victory"}, {"status": "victory", "missionNumber": 0}):
        state, report = _process(default_v1_state(), result)
        assert report["processed"] and state["missionNumber"] == 2
