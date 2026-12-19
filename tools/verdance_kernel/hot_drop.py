"""Hot drop: load the field while the player chooses, then drop the company into the running game.

Picking a sortie fixes the map and the enemy; only the company is still open. So the kernel builds
and launches as soon as the sortie is chosen, with every pack the company could send compiled into
the mission, and the game sits loaded and paused with nothing of ours on the field. When the player
presses Drop, the kernel writes the final roster to a small file in BAR's data folder; the
Verdance hot-drop widget reads it, hands it to the campaign gadget (which spawns those packs on the
pad) and leaves the field paused: the fight starts when the player switches over and unpauses.
The load (about 40 seconds) happens while the player reads and chooses.

    outbox/hot_drop.json                       the armed token; the mission builder copies it into
                                               the mission (mission.hotDrop.token)
    <BAR data>/LuaUI/Config/verdance/drop.txt  "token|pack,pack|unitdef:n,unitdef:n" on Drop

The token keeps a stale drop file from a previous game from ever dropping anyone.
"""
from __future__ import annotations

import ctypes
import json
import os
import secrets
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Iterable

from verdance.common import utc_now

ARM_FILE = ("outbox", "hot_drop.json")
DROP_REL = ("LuaUI", "Config", "verdance", "drop.txt")


def arm_path(ws: Path) -> Path:
    return Path(ws).joinpath(*ARM_FILE)


def drop_path(bar_root: str | Path) -> Path:
    return Path(bar_root).joinpath(*DROP_REL)


def arm(ws: Path, bar_root: str | Path | None) -> str:
    """A new token for this launch. Clears any drop file a previous game left behind."""
    token = secrets.token_hex(6)
    p = arm_path(ws)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"token": token, "armedAt": utc_now()}) + "\n", encoding="utf-8")
    if bar_root:
        try:
            drop_path(bar_root).unlink()
        except OSError:
            pass
    return token


def disarm(ws: Path) -> None:
    """An ordinary drop: the mission spawns the company at the start, as before."""
    try:
        arm_path(ws).unlink()
    except OSError:
        pass


# The shop's fields the gadget reads (logistics.lua spawnCommerceDeployKit / armPendingDeliveries).
_KIT_FIELDS = ("kind", "listingId", "label", "unitDef", "count", "packageTag", "healthFracMin", "healthFracMax",
               "loan", "factoryDef", "product", "seedCount", "metalIncome", "energyIncome",
               "id", "mode", "sourceMapId", "sourceLabel", "etaSeconds", "status")


def kit_field(deploy: Iterable[dict], pending: Iterable[dict]) -> str:
    """What the shop sends with the drop: items split by ';', fields 'k=v' split by ','.
    The field loaded while the player was still shopping, so the drop, not the seed, carries
    the kit; a delivery in transit is kind=pending (crew.lua decodeKit)."""
    def item(rec: dict, kind: str | None = None) -> str:
        out = []
        for k in _KIT_FIELDS:
            v = kind if (k == "kind" and kind) else rec.get(k)
            if v is None or v == "":
                continue
            if isinstance(v, bool):
                v = int(v)
            out.append(f"{k}={str(v).translate(str.maketrans('', '', ',;|='))}")
        return ",".join(out)
    rows = [item(d) for d in deploy if isinstance(d, dict)]
    rows += [item(p, "pending") for p in pending if isinstance(p, dict)
             and str(p.get("status") or "in_transit") == "in_transit"]
    return ";".join(r for r in rows if r)


def drop_line(token: str, band: Iterable[str], reserve: dict[str, int], kit: str | None = None,
              walker: str | None = None) -> str:
    """token|packs|units[|kit[|walker]]. walker is the suit's body when the company wears one: a
    field loaded without a commander fields it at the drop (crew.lua fieldWalker)."""
    packs = ",".join(str(h) for h in band if str(h))
    units = ",".join(f"{d}:{int(n)}" for d, n in sorted(reserve.items()) if int(n or 0) > 0)
    line = f"{token}|{packs}|{units}"
    if kit is not None or walker is not None:
        line += f"|{kit or ''}"
    if walker is not None:
        line += f"|{''.join(ch for ch in str(walker) if ch.isalnum() or ch == '_')}"
    return line


def write_drop(bar_root: str | Path, line: str) -> Path:
    p = drop_path(bar_root)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(line + "\n", encoding="utf-8")
    os.replace(tmp, p)              # the widget never reads half a line
    return p


def record_roster(ws: Path, band: list[str], aces: list[str]) -> None:
    """The launch compiled every candidate; the files the homecoming reads name who actually went."""
    for rel in (("outbox", "hub_deploy_plan.latest.json"), ("outbox", "next_sortie_order.json"),
                ("outbox", "next_mission_intent.json")):
        p = Path(ws).joinpath(*rel)
        if not p.is_file():
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8-sig"))
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(data, dict):
            continue
        data["crewBand"] = list(band)
        data["deployAces"] = list(aces)
        p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


# ---- the engine window (Windows) ---------------------------------------------------------------

def _windows_of(pid: int) -> list[int]:
    if sys.platform != "win32":
        return []
    user32 = ctypes.windll.user32
    found: list[int] = []
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def each(hwnd, _):
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(proto(each), 0)
    return found


def keep_behind(pid: int, until: threading.Event, seconds: float = 90.0) -> threading.Thread:
    """While the field loads, hand the screen back to whatever had it (the hub's browser).

    The engine window is never minimized or pushed to the bottom any more. On a new laptop
    (2026-11-04), BAR minimized while it loaded and restored without activation came back as a
    transparent window that took no clicks, and the match never showed. So the window is left
    alone; once it appears and takes the foreground, the window that had the foreground when the
    field started loading gets it back, once. If Windows refuses (its foreground lock), BAR simply
    stays in front and the player switches back to the hub."""
    prev = ctypes.windll.user32.GetForegroundWindow() if sys.platform == "win32" else 0

    def run() -> None:
        if sys.platform != "win32" or not prev:
            return
        user32 = ctypes.windll.user32
        end = time.time() + seconds
        while time.time() < end and not until.is_set():
            mine = _windows_of(pid)
            if mine and user32.GetForegroundWindow() in mine:
                _take_foreground(prev)
                return
            until.wait(0.5)
    t = threading.Thread(target=run, name="va-hotdrop-behind", daemon=True)
    t.start()
    return t


def _take_foreground(hwnd: int) -> bool:
    """SetForegroundWindow from a background process: Windows allows it right after an input
    event, so tap Alt first (the usual way round the foreground lock)."""
    user32 = ctypes.windll.user32
    try:
        user32.keybd_event(0x12, 0, 0, 0)          # VK_MENU down
        user32.keybd_event(0x12, 0, 0x0002, 0)     # VK_MENU up
    except Exception:  # noqa: BLE001
        pass
    return bool(user32.SetForegroundWindow(hwnd))


def wake_behind(pid: int) -> bool:
    """The company is dropping: bring BAR to the front, restored and active, so it draws and the
    player is in the match. (Restoring it without activation, under the hub, is what left the new
    laptop with a transparent window.)"""
    if sys.platform != "win32":
        return False
    user32 = ctypes.windll.user32
    ok = False
    for hwnd in _windows_of(pid):
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)                               # SW_RESTORE
        ok = _take_foreground(hwnd) or ok
    return ok


def stop_engine(pid: int) -> bool:
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(int(pid)), "/F"], capture_output=True, timeout=15)
        else:
            os.kill(int(pid), 15)
        return True
    except Exception:  # noqa: BLE001
        return False


def status_of(hot: dict[str, Any] | None, watch_phase: str | None) -> dict[str, Any]:
    """loading → ready (the level is in, paused, waiting) → dropped; none when nothing is armed."""
    if not hot:
        return {"phase": "none"}
    if hot.get("dropped"):
        # once the fight is over (result home, or BAR closed) the drop is history
        phase = "none" if watch_phase in ("home", "closed-without-result") else "dropped"
    elif watch_phase == "in-game":
        phase = "ready"
    elif watch_phase in ("launching", None, "idle"):
        phase = "loading"
    else:
        phase = "closed"
    return {"phase": phase, "mapId": hot.get("mapId"), "token": hot.get("token"), "armedAt": hot.get("at"),
            "plan": hot.get("plan"), "choiceId": hot.get("choiceId")}
