"""Hearth talks must survive a hub reload and cannot be sealed twice."""
from __future__ import annotations

import json
import sys
import tempfile
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from verdance.company import hero_observe  # noqa: E402
from verdance.hub.apply_result_to_hub import rebuild_hub  # noqa: E402
from verdance_kernel import CampaignKernel  # noqa: E402
from verdance_kernel.server import make_handler  # noqa: E402

PAIR = "anvil__volt"
TALK = "anvil__volt:C"


@contextmanager
def campaign():
    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp)
        catalog = Path("data/story/camp_talks.json")
        talks = json.loads((ROOT / catalog).read_text(encoding="utf-8"))["talks"]
        written = next(t for t in talks if t["id"] == TALK)
        generated = dict(written, id="generated", generated=True)
        (ws / catalog).parent.mkdir(parents=True)
        (ws / catalog).write_text(json.dumps({"talks": [written, generated]}), encoding="utf-8")
        path = ws / "state" / "campaign_state.json"
        path.parent.mkdir()
        state = {"missionNumber": 2, "company": {"sealed": True, "band": ["anvil", "volt"]}}
        path.write_text(json.dumps(state), encoding="utf-8")
        yield CampaignKernel(ws), path


def test_camp_talk_persists_bond_and_talks_done():
    with campaign() as (kernel, path):
        result = kernel.camp_talk(talk_id=TALK, hero_a="volt", hero_b="anvil")
        assert result["ok"], result
        state = json.loads(path.read_text(encoding="utf-8"))
        bond = state["attachments"]["pairBonds"][PAIR]
        assert bond["points"] == result["receipt"]["after"] > result["receipt"]["before"]
        assert bond["talksDone"] == [TALK]
        assert state["missionNumber"] == 2
        tape = hero_observe.observe_tape(kernel.ws)
        assert json.loads(tape.read_text(encoding="utf-8"))["talkId"] == TALK


def test_camp_talk_drops_out_of_eligible():
    with campaign() as (kernel, _):
        before = rebuild_hub(kernel.ws)["hub"]["supportWeb"]
        assert TALK in {t["id"] for t in before["eligibleTalks"]}
        with patch.object(hero_observe, "try_append_camp_talk", side_effect=OSError):
            result = kernel.camp_talk(talk_id=TALK, hero_a="anvil", hero_b="volt")
        assert result["ok"], result
        hub = CampaignKernel(kernel.ws).get_hub_surface()["hub"]
        assert result["aces"] == hub["aces"]
        assert result["supportWeb"] == hub["supportWeb"]
        assert hub["supportWeb"]["pairBonds"][PAIR]["talksDone"] == [TALK]
        assert TALK not in {t["id"] for t in hub["supportWeb"]["eligibleTalks"]}


def test_camp_talk_rejects_unknown_generated_mismatched_and_repeat():
    with campaign() as (kernel, path):
        def reject(talk_id, b="volt"):
            before = path.read_bytes()
            result = kernel.camp_talk(talk_id=talk_id, hero_a="anvil", hero_b=b)
            assert result["ok"] is False and result["error"]
            assert path.read_bytes() == before

        reject("")
        reject("unknown")
        reject("generated")
        reject(TALK, "ketha")
        assert kernel.camp_talk(talk_id=TALK, hero_a="volt", hero_b="anvil")["ok"]
        reject(TALK)


def test_camp_talk_route_is_wired():
    with campaign() as (kernel, _):
        handler = make_handler(kernel, kernel.ws / "app" / "showoff")
        body = json.dumps({"talkId": TALK, "a": "anvil", "b": "volt"}).encode()
        request = Mock(path="/api/camp-talk", headers={"Content-Length": str(len(body))},
                       rfile=BytesIO(body))
        handler.do_POST(request)
        status, data, _ = request._send.call_args.args
        assert status == 200, data
        assert json.loads(data)["ok"] is True
