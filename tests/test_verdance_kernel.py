"""Kernel surface tests (Phases 1–4 stubs)."""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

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


def test_reset_campaign_spares_own_kernel_pid():
    k = CampaignKernel(ROOT)
    with patch("verdance_kernel.api.run_ps1", return_value={"ok": True}) as run:
        assert k.reset_campaign(confirm="YES")["ok"]

    run.assert_called_once_with(
        ROOT / "scripts" / "player" / "reset_campaign.ps1", ROOT,
        extra_args=["-KeepPid", str(os.getpid())], timeout=180,
    )


def test_reset_campaign_clears_inflight_memory():
    k = CampaignKernel(ROOT)
    k._hot = {"token": "old-sortie", "dropped": True}
    keep_behind = k._hot_behind = threading.Event()
    k._last_advance = {"ok": True}
    k._last_deploy = {"ok": False}
    k._error = "old deploy error"
    k._deploy_phase = "failed"

    with patch("verdance_kernel.api.run_ps1", return_value={"ok": False}):
        assert not k.reset_campaign(confirm="YES")["ok"]
    assert not keep_behind.is_set()
    assert k.status()["hotDrop"]["phase"] == "dropped"

    with patch("verdance_kernel.api.run_ps1", return_value={"ok": True}):
        assert k.reset_campaign(confirm="YES")["ok"]

    status = k.status()
    assert status["hotDrop"] == {"phase": "none"}
    assert status["lastAdvance"] is None
    assert status["lastDeploy"] is None
    assert status["error"] is None
    assert status["deployPhase"] == "idle"
    assert keep_behind.is_set()
    assert k._hot_behind is None


def test_reset_script_guards_keep_pid():
    script = (ROOT / "scripts" / "player" / "reset_campaign.ps1").read_text(encoding="utf-8")
    assert re.search(r"\bparam\([^)]*\[int\]\s*\$KeepPid\s*=\s*0\b[^)]*\)", script)
    assert re.search(
        r"foreach\s*\(\$c in \$conns\)\s*\{\s*"
        r"if\s*\(\$KeepPid -gt 0 -and \$c\.OwningProcess -eq \$KeepPid\)\s*\{"
        r"[^}]*\bcontinue\s*\}\s*"
        r'Write-Host "[^"\n]*"\s*Stop-Process -Id \$c\.OwningProcess\b',
        script,
    )


def test_save_load_campaign_roundtrip():
    """Named portal slots rewind the belief world along with the campaign."""
    state = Path("state/campaign_state.json")
    belief = Path("state/belief")
    at_a = {
        state: b'{"missionNumber": 2}\r\n',
        belief / "verdance.engine.pkl": b"\x80\x04\x00\xff",
        belief / "verdance.engine.pkl.seen.json": b'{"seen": ["a"]}\r\n',
        belief / "faction.engine.pkl": b"faction A\x00",
        belief / "jobs" / "1.job.json": b'{"minute": 1}\n',
        Path("outbox/intel.latest.json"): b'{"intel": "A"}\r\n',
        Path("outbox/readings.latest.json"): b'{"readings": "A"}\n',
        Path("outbox/camp.latest.json"): b'{"camp": "A"}\n',
    }
    extra = belief / "later.engine.pkl"
    at_b = {rel: b"later " + contents for rel, contents in at_a.items()}
    at_b[state] = b'{"missionNumber": 3}\n'
    at_b[extra] = b"new belief"

    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        ws = Path(tmp)
        k = CampaignKernel(ws)
        for rel, contents in at_a.items():
            (ws / rel).parent.mkdir(parents=True, exist_ok=True)
            (ws / rel).write_bytes(contents)

        saved = k.save_campaign(slot="earlier", label="Earlier")
        assert saved["ok"], saved
        slot = ws / "state" / "saves" / "earlier"
        meta = json.loads((slot / "meta.json").read_text(encoding="utf-8"))
        assert set(meta["files"]) == {
            "campaign_state.json", "belief", "outbox/intel.latest.json",
            "outbox/readings.latest.json", "outbox/camp.latest.json",
        }
        for rel, contents in at_a.items():
            in_slot = rel.relative_to("state") if rel.is_relative_to("state") else rel
            assert (slot / in_slot).read_bytes() == contents

        for rel, contents in at_b.items():
            (ws / rel).write_bytes(contents)
        unrelated = ws / "outbox" / "unrelated.json"
        unrelated.write_bytes(b"{}")
        assert not k.load_campaign(slot="earlier", confirm="no")["ok"]
        assert (ws / state).read_bytes() == at_b[state]

        def check_hub_inputs():
            for rel, contents in at_a.items():
                assert (ws / rel).read_bytes() == contents
            assert not (ws / extra).exists()
            return {"ok": True}

        with patch.object(k, "rebuild_hub", side_effect=check_hub_inputs) as rebuild:
            loaded = k.load_campaign(slot="earlier", confirm="YES")
        rebuild.assert_called_once()
        assert loaded["ok"], loaded
        backup = Path(loaded["backup"])
        assert backup.read_bytes() == at_b[state]
        for rel, contents in at_b.items():
            if rel != state:
                in_backup = rel.relative_to("state") if rel.is_relative_to("state") else rel
                assert (backup.with_suffix("") / in_backup).read_bytes() == contents

        legacy = ws / "state" / "saves" / "legacy"
        legacy.mkdir()
        legacy_state = b'{"missionNumber": 1}\n'
        (legacy / state.name).write_bytes(legacy_state)
        listed = {entry["id"]: entry for entry in k.list_saves()["saves"]}
        assert listed["earlier"]["label"] == "Earlier"
        assert listed["legacy"]["missionNumber"] == 1

        def check_legacy_hub_inputs():
            assert (ws / state).read_bytes() == legacy_state
            assert not (ws / belief).exists()
            for rel in at_a:
                if rel.is_relative_to("outbox"):
                    assert not (ws / rel).exists()
            return {"ok": True}

        with patch.object(k, "rebuild_hub", side_effect=check_legacy_hub_inputs) as rebuild:
            loaded = k.load_campaign(slot="legacy", confirm="YES")
        rebuild.assert_called_once()
        assert loaded["ok"], loaded
        assert unrelated.read_bytes() == b"{}"

        # Overwriting the original slot with this campaign must drop its old belief.
        replaced = k.save_campaign(slot="earlier")
        assert replaced["meta"]["files"] == [state.name]
        assert not (slot / "belief").exists()
        assert not (slot / "outbox").exists()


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
