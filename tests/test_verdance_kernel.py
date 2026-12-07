"""Kernel surface tests (Phases 1–4 stubs)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))

from verdance_kernel import CampaignKernel, phase_status  # noqa: E402
from verdance_kernel import steam as steam_mod  # noqa: E402
from verdance_kernel import surface as surface_mod  # noqa: E402
from verdance_kernel.phases import PHASES  # noqa: E402


def test_phase_registry():
    st = phase_status()
    assert st["schemaVersion"].startswith("verdance-ship-phases")
    assert "1" in PHASES and PHASES["1"]["status"] == "live"
    assert "2" in PHASES and PHASES["2"]["status"] == "live"


def test_kernel_status_and_hub():
    k = CampaignKernel(ROOT)
    st = k.status()
    assert st["schemaVersion"].startswith("verdance-campaign-kernel")
    assert st["capabilities"]["stamp"] is True
    assert st["capabilities"]["autoApply"] is True
    hub = k.get_hub_surface()
    # hub may need rebuild in clean trees; rebuild if missing
    if not hub.get("ok"):
        rep = k.rebuild_hub()
        assert rep.get("ok")
        hub = k.get_hub_surface()
    assert hub.get("ok")
    assert "missionNumber" in hub["hub"]


def test_steam_mirror_and_achievement():
    k = CampaignKernel(ROOT)
    m = steam_mod.cloud_mirror(ROOT)
    # ok only if campaign_state exists
    if (ROOT / "state" / "campaign_state.json").is_file():
        assert m.get("ok")
        assert (ROOT / "state" / "steam" / "cloud" / "campaign_state.json").is_file()
    u = steam_mod.unlock_achievement(ROOT, "FIRST_SORTIE", detail="unit-test")
    assert u.get("ok")
    st = steam_mod.status(ROOT)
    assert "FIRST_SORTIE" in st.get("unlocked", [])


def test_campaign_surface_write():
    surf = surface_mod.write_surface(ROOT)
    assert surf["schemaVersion"].startswith("verdance-campaign-surface")
    path = Path(surf["path"])
    assert path.is_file()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert "choices" in data
    assert "ketha" in data


def test_purchase_missing_listing():
    k = CampaignKernel(ROOT)
    r = k.purchase("")
    assert r.get("ok") is False


def test_save_load_campaign_roundtrip(tmp_path=None):
    """Named portal slots: save → list → load (with YES confirm)."""
    import shutil

    k = CampaignKernel(ROOT)
    sp = ROOT / "state" / "campaign_state.json"
    if not sp.is_file():
        return  # nothing to snapshot in a bare tree
    slot = "unit_test_portal_slot"
    saves = ROOT / "state" / "saves" / slot
    if saves.exists():
        shutil.rmtree(saves)
    try:
        r = k.save_campaign(slot=slot, label="unit test", note="test_save_load_campaign_roundtrip")
        assert r.get("ok"), r
        assert r.get("slot") == slot
        listed = k.list_saves()
        assert listed.get("ok")
        ids = {s["id"] for s in listed.get("saves") or []}
        assert slot in ids
        denied = k.load_campaign(slot=slot, confirm="no")
        assert denied.get("ok") is False
        loaded = k.load_campaign(slot=slot, confirm="YES")
        assert loaded.get("ok"), loaded
    finally:
        if saves.exists():
            shutil.rmtree(saves)


def test_live_report_fresh_matching_and_stale():
    """/api/live serves the minimap's live report only for the dropped mission and only while fresh."""
    import json, os, tempfile, time
    ws = Path(tempfile.mkdtemp(prefix="va_live_"))
    (ws / "outbox").mkdir()
    bar = ws / "bar" / "data"
    live_dir = bar / "LuaUI" / "Config" / "verdance"
    live_dir.mkdir(parents=True)
    (ws / "verdance_config.json").write_text(json.dumps({"barDataRoot": str(bar)}), encoding="utf-8")
    (ws / "outbox" / "next_mission_intent.json").write_text(json.dumps({"missionId": "va_007"}), encoding="utf-8")
    k = CampaignKernel(ws)
    assert k.live() == {"live": False}
    report = {"schema": "verdance-live/1", "missionId": "va_007", "mapId": "greenest_fields", "zones": {}, "heroes": []}
    path = live_dir / "live.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    assert k.live()["live"] is True
    path.write_text(json.dumps(dict(report, missionId="va_006")), encoding="utf-8")
    assert k.live()["live"] is False  # a report from an earlier match
    path.write_text(json.dumps(report), encoding="utf-8")
    old = time.time() - 60
    os.utime(path, (old, old))
    assert k.live()["live"] is False  # BAR closed: the board goes back to belief


def test_status_reports_build_commit():
    import subprocess, tempfile
    from unittest import mock
    from verdance_kernel import api as kapi
    ws = Path(tempfile.mkdtemp(prefix="va_build_"))
    (ws / "release_manifest.json").write_text(json.dumps({"sourceCommit": "abcdef0123456789"}), encoding="utf-8-sig")
    st = CampaignKernel(ws).status()
    assert st["buildCommit"] == "abcdef0"
    # no manifest: git answers
    (ws / "release_manifest.json").unlink()
    fake = subprocess.CompletedProcess([], 0, stdout="1234567\n", stderr="")
    with mock.patch.object(kapi.subprocess, "run", return_value=fake) as run:
        assert CampaignKernel(ws).status()["buildCommit"] == "1234567"
        assert run.call_args[0][0] == ["git", "rev-parse", "--short", "HEAD"]
    # neither
    with mock.patch.object(kapi.subprocess, "run", side_effect=FileNotFoundError):
        assert CampaignKernel(ws).status()["buildCommit"] is None
