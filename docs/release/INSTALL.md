# Installing Verdance's Ashes (Alpha)

## Requirements

- Windows 10/11
- Beyond All Reason installed (the standard installer from beyondallreason.info),
  launched at least once so its launcher has downloaded the engine and the game
- ~50 MB free disk space for the package itself
- Up to ~700 MB more in your **BAR install** for campaign maps, if you don't
  already have them. The campaign uses seven community maps and fetches each one
  the first time a mission needs it, from Beyond All Reason's own content
  service. The first mission needs about 100 MB; the rest arrive as you go.
- An internet connection the first time each new map comes up

Python: the zip build embeds a portable Python runtime in `runtime\`, so nothing
needs installing. If you cloned the git repository instead, install Python 3.10+
from python.org (tick "Add python.exe to PATH"); `SETUP.bat` tells you if it
cannot find a working one.
The maps are not bundled: they belong to their authors and your BAR client
downloads them from the same place it always does.

## Steps

1. Unzip the package anywhere you like (e.g. `Documents\VerdanceAshes`).
   Avoid folders that need admin rights (like `Program Files`).
2. Double-click `PLAY.bat`. If Windows shows "Windows protected your PC"
   (it does for any downloaded .bat), click **More info**, then **Run anyway**.
   The first time, PLAY runs the SETUP steps for you (you can still double-click
   `SETUP.bat` first if you prefer):
   - It auto-detects your BAR install: the standard installer
     (`%LOCALAPPDATA%\Programs\Beyond-All-Reason\data`), Program Files, then
     Steam libraries. If it cannot find one it tells you why and waits; run
     `SETUP.bat` yourself so it can **ask you for the path** to the `data`
     folder (the one containing `engine\`; a stock install has no `games\`
     yet, and SETUP makes it) and remember it in `verdance_config.json`.
   - It needs an engine: if BAR has never been launched there is no
     `engine\*\spring.exe` yet. Launch BAR once, then run PLAY (or SETUP) again.
   - It copies `VerdanceAshes.sdd` into BAR's `data\games\` folder, set to depend
     on the Beyond All Reason version your launcher downloaded (every drop
     re-checks, so BAR updates are picked up).
   - It downloads the seven campaign maps into BAR's `data\maps\` folder (about 670 MB
     the first time, from BAR's own map service; maps already there are skipped).
     PLAY.bat checks them again every time it starts, and each drop checks its own map.
   - It writes a fresh campaign state (mission 1), then opens the war map.
     Leave the PLAY window open. If something goes wrong the window stays open,
     and a copy of what it printed is in `logs\play_*.txt`.
3. `RESET.bat` starts the campaign over whenever you want (old save kept in
   `state\backups\`).

## The play loop

`PLAY.bat` starts the campaign kernel (a war map on `http://127.0.0.1:8770`,
opened in your browser) and leaves it running -- leave the window open:

```
job -> Choose this job (BAR loads behind the hub)
       -> Camp talks -> Who goes -> What comes (reserve, mercenaries)
       -> Drop (Drop when ready while the field loads) -> unpause in BAR -> play
   |-- the kernel's BAR bridge brings the result home automatically
   +-- back on the war map: hire mercs, rest, talk, or take the next drop
```

You do not need to re-run PLAY.bat between sorties. Close the window to stop.

### Same-map seamless continue

On victory/partial, if the next contracts are on the **same map**, the match does
**not** GameOver. Debrief: press **1 / 2 / 3** to continue. Heroes, wrecks, and
field units carry forward; a new enemy camp reseeds at the new target.

## Troubleshooting

- **"Could not locate a Beyond All Reason data directory"** -- re-run SETUP.bat and
  enter the `data` folder that contains `engine\` when it asks. You can
  also edit `barDataRoot` in `verdance_config.json` by hand; it is authoritative.
- **"No engine with spring.exe found"** -- BAR is installed but has never run.
  Launch BAR once so it installs an engine, then run SETUP.bat again.
- **"No working Python 3.10+ was found"** (git clone only) -- install Python from
  python.org with "Add python.exe to PATH", or use the zip build, which embeds it.
  The Microsoft Store `python` stub does not count; SETUP skips it on purpose.
- **BAR closes at once with `Dependent archive "Beyond All Reason ..." not found`** --
  the campaign could not find the game BAR downloaded. Start BAR from its own
  launcher once, let it finish updating, close it, and run SETUP.bat again.
- **BAR launches vanilla skirmish instead of the mission** -- the mutator isn't installed;
  re-run SETUP.bat and check that `data\games\VerdanceAshes.sdd\modinfo.lua` exists.
- **BAR closes instantly, or `Dependent archive "<map name>" not found`** -- the
  mission's map isn't installed and couldn't be downloaded. This is fatal inside
  BAR itself, before the campaign loads, so it looks like a crash. The Drop
  downloads the map first (up to 30 minutes on a slow line; the hub shows the
  progress from `outbox\provision.latest.json`). Check your connection and try
  again; to fetch every map up front, run:
  `runtime\python\python.exe -m verdance.world.map_provisioner --check-all`
  from the game folder with `set PYTHONPATH=tools` first (or just run SETUP.bat again).
  As a last resort, join any BAR lobby on that map once and let the client pull it.
- **"BAR has ..., but the campaign needs exactly ..."** -- BAR has another version of
  a campaign map (e.g. Greenest Fields 1.3.1; the campaign uses 1.3). It does not
  count, and a lobby may fetch the newer one. The message names the file the campaign
  needs and the folder it goes in; run SETUP.bat again once you are online.
- **Mission ends but nothing advances** -- check the kernel's status page
  (`http://127.0.0.1:8770/api/status`) and BAR's `data\infolog.txt` for
  `VA_RESULT_JSON` lines. Then export a feedback bundle (below).
- **Reset everything** -- run `RESET.bat` (campaign restarts at mission 1;
  your BAR install is untouched).
- **Uninstall** -- delete `data\games\VerdanceAshes.sdd` from your BAR install and delete
  the unzipped package folder.

## Sending feedback

In the hub: **System menu → Export feedback bundle**. It writes
`export\feedback_<stamp>.zip` with your campaign state and the logs the kernel
needs to reproduce the problem. Attach it to an issue at
<https://github.com/AQuantumArchitect/VerdanceAshes/issues> and say what you
did, what you expected, and what happened.
