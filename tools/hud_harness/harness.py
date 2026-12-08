#!/usr/bin/env python3
"""Run the pass-7 widgets under a stubbed Spring/gl in liblua5.4 (ctypes). Catches runtime
errors in draw/update paths that a syntax check cannot. Not BAR; a smoke test."""
import ctypes, glob, json, os
import liblua  # noqa: E402  (tools/hud_harness: finds Lua 5.4 on Linux or Windows)
HERE = os.path.dirname(os.path.abspath(__file__))
# Fixtures: the repo's own (tools/hud_harness → workspace root), overridable with VA_FIXTURES / VA_WS.
WS = os.environ.get("VA_WS") or os.path.abspath(os.path.join(HERE, "..", ".."))
FIX = os.environ.get("VA_FIXTURES") or os.path.join(HERE, "fixtures")
WIDGETS = os.environ.get("VA_WIDGETS") or os.path.join(WS, "mod", "VerdanceAshes.sdd", "luaui", "Widgets")
INCLUDE = os.environ.get("VA_INCLUDE") or os.path.join(WS, "mod", "VerdanceAshes.sdd", "luaui", "Include")
so = liblua.paths()[0]
L = ctypes.CDLL(so)
L.luaL_newstate.restype = ctypes.c_void_p
L.luaL_openlibs.argtypes = [ctypes.c_void_p]
L.luaL_loadbufferx.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_char_p]
L.lua_pcallk.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
L.lua_tolstring.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
L.lua_tolstring.restype = ctypes.c_char_p
L.lua_settop.argtypes = [ctypes.c_void_p, ctypes.c_int]

def run(st, src, name):
    rc = L.luaL_loadbufferx(st, src.encode(), len(src.encode()), name.encode(), b"t")
    if rc != 0:
        raise SystemExit("LOAD " + L.lua_tolstring(st, -1, None).decode())
    rc = L.lua_pcallk(st, 0, 0, 0, None, None)
    if rc != 0:
        raise SystemExit("RUN  " + L.lua_tolstring(st, -1, None).decode())

# ---- fixtures: zone map from authored json
auth = json.load(open(os.path.join(WS, 'data', 'zone_maps', 'authored', 'the_rock_jungle.authored.zone_map.json'), encoding='utf-8-sig'))
def lua(v, ind=0):
    pad = "  " * ind
    if v is None: return "nil"
    if isinstance(v, bool): return "true" if v else "false"
    if isinstance(v, (int, float)): return repr(v)
    if isinstance(v, str): return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list): return "{" + ",".join(lua(x, ind+1) for x in v) + "}"
    if isinstance(v, dict):
        rows = []
        for k, x in v.items():
            ks = str(k); key = ks if ks.isidentifier() else f'[{json.dumps(ks)}]'
            rows.append(pad + "  " + key + " = " + lua(x, ind+1))
        return "{\n" + ",\n".join(rows) + "\n" + pad + "}"
    return json.dumps(str(v))
zones = []
for z in auth['zones']:
    zones.append({k: z.get(k) for k in ('zoneId','label','role','shape','cellGrid','cells','bounds','anchor') if z.get(k) is not None})
zone_map_lua = "return " + lua({"mapId": auth['mapId'], "zones": zones})
os.makedirs(os.path.join(HERE, 'fx'), exist_ok=True); open(os.path.join(HERE, 'fx/zone_map_current.lua'), 'w').write(zone_map_lua)
intel_lua = open(os.path.join(FIX, 'va_intel_current.lua'), encoding='utf-8').read()
pad_lua = open(os.path.join(FIX, 'va_pad_current.lua'), encoding='utf-8').read()
# give the intel a faction and an objective zone believed held
intel_lua = intel_lua.replace('held = {\n        v = 0.58,\n        c = 0.161,\n        state = "stale",', 'held = {\n        v = 0.58,\n        c = 0.161,\n        state = "stale", faction = "armada",', 1)
zids = [z['zoneId'] for z in auth['zones']]
mission_lua = "return " + lua({
    "missionId": "test_m1", "missionNumber": 1, "title": "Test", "deploymentMapId": auth['mapId'], "deploymentZoneId": "TRJ_SW_LANE",
    "pad": {"zoneId": "TRJ_SW_LANE"},
    "objective": {"description": "Take Central Gate and hold it until the clock.", "kind": "seize_lane", "targetZoneId": zids[3], "requiredFrames": 19800, "secondaryCaptureZoneIds": [zids[5]]},
    "storyIntent": {"title": "Ash on the Gate", "storyReason": "The gate feeds the jungle.", "briefing": {"lines": ["Land quiet. Wreck loud. Lift with everyone.", "Second line."]}},
    "difficulty": {"label": "Expected opposition: reinforced, fortified"},
    "heroes": [{"id": "vane", "name": "Vane", "missionCritical": True, "level": 5, "rank": "Captain"}, {"id": "grath", "name": "Grath", "missionCritical": False, "level": 2, "rank": "Runner"}],
    "playableSetup": {"forces": [{"teamID": 0, "groups": [{"units": [{"unitDefName": "corthud", "count": 6}, {"unitDefName": "legrezbot", "count": 2}]}]}]},
})
files = {
    "singleplayer/verdance_ashes/generated/va_current.lua": mission_lua,
    "singleplayer/verdance_ashes/generated/zone_map_current.lua": zone_map_lua,
    "singleplayer/verdance_ashes/generated/va_intel_current.lua": intel_lua,
    "singleplayer/verdance_ashes/generated/va_pad_current.lua": pad_lua,
}
# VA_SEED_DIR: a real sortie's generated seed (tools/screen_tour_v1.py) in place of the fixtures. The
# in-match game rules (RULES below) stay the fixture's: the rail draws fixture people on a real mission.
SEED = os.environ.get("VA_SEED_DIR")
if SEED:
    for name in ("va_current.lua", "zone_map_current.lua", "va_intel_current.lua", "va_pad_current.lua"):
        f = os.path.join(SEED, name)
        if os.path.isfile(f):
            files["singleplayer/verdance_ashes/generated/" + name] = open(f, encoding="utf-8", errors="replace").read()
for inc in sorted(os.listdir(INCLUDE)):   # every UI library (va_hud, va_ash_tokens, va_board, va_json, ...)
    files["luaui/Include/" + inc] = open(os.path.join(INCLUDE, inc), encoding='utf-8').read()
    files["LuaUI/Include/" + inc] = files["luaui/Include/" + inc]
files["LuaRules/Configs/va_active.lua"] = open(os.path.join(WS, "mod", "VerdanceAshes.sdd", "luarules", "configs", "va_active.lua"), encoding='utf-8').read()
fx_json = json.dumps(files, ensure_ascii=False)

heroes_json = json.dumps([
    {"id": "vane", "name": "Vane", "unit": 101, "hp": 0.72, "x": 1200, "z": 7000, "onPad": True, "zone": "TRJ_SW_LANE", "crit": True, "level": 5, "rank": "Captain", "vet": "hardened", "state": "alive", "dist": 120},
    {"id": "grath", "name": "Grath", "unit": 102, "hp": 0.3, "x": 4000, "z": 3000, "onPad": False, "zone": zids[3], "crit": False, "level": 2, "rank": "Runner", "vet": "", "state": "alive", "dist": 4900},
    {"id": "tal", "name": "Tal", "x": 5000, "z": 5000, "zone": zids[5], "state": "down", "feature": 7},
])
states_json = json.dumps({"vane": {"name": "Vane", "state": "alive", "missionCritical": True}, "grath": {"name": "Grath", "state": "alive"}, "old": {"name": "Old Roe", "state": "lost"}})

prelude = r'''
local FILES = FX_JSON
json_decode = nil
do
  -- reuse our own decoder for the fixture map
  local chunk = loadfile(FX_JSON_LUA)
  json_decode = chunk().decode
end
local FS = json_decode(FILES)
_G.VFS = { Include = function(path)
  local src = FS[path]
  if not src then error("VFS.Include missing " .. tostring(path)) end
  local f, err = load(src, path)
  if not f then error(err) end
  return f()
end, FileExists = function(p) return FS[p] ~= nil end, LoadFile = function(p) return FS[p] end }
_G.Game = { mapSizeX = 8192, mapSizeZ = 8192 }
_G.GL = { LINES = 1, LINE_LOOP = 2, QUADS = 7, POINTS = 0, TRIANGLES = 4, TRIANGLE_FAN = 6 }
local calls = { text = 0, rect = 0, vertex = 0 }
_G.CALLS = calls
_G.gl = {
  Color = function() end, Rect = function() calls.rect = calls.rect + 1 end, Text = function(s) calls.text = calls.text + 1; assert(type(s) == "string" or type(s) == "number", "gl.Text non-string") end,
  GetTextWidth = function(s) return #tostring(s) * 0.6 end, LineWidth = function() end, PointSize = function() end,
  BeginEnd = function(mode, fn) fn() end, Vertex = function() calls.vertex = calls.vertex + 1 end, Texture = function() end, TexCoord = function() end,
  Shape = function() end, Scissor = function() end, DepthTest = function() end, Blending = function() end, ColorMask = function() end,
  -- display lists: the builder runs at once (so its errors surface here), the id replays for nothing
  CreateList = function(fn, ...) fn(...); LISTS = (LISTS or 0) + 1; return LISTS end, CallList = function() end, DeleteList = function() end,
}
_G.RULES = { va_pad_x = 1578, va_pad_z = 6357, va_pad_r = 560, va_pad_zone = "TRJ_SW_LANE", va_objective_x = 4000, va_objective_z = 3000,
  va_secondary_total = 2, va_sec1_label = "Fuel dump", va_sec1_req = 1, va_sec1_x = 5000, va_sec1_z = 5000, va_sec1_kind = "structure",
  va_sec2_label = "RECOVER: Tal", va_sec2_req = 0, va_sec2_x = 5100, va_sec2_z = 5100, va_sec2_kind = "hero_recover",
  va_objective_total = 5, va_objective_destroyed = 2, va_pad_people = 1, va_pad_units = 4, va_pad_off_units = 3, va_pad_off_structures = 2, va_pad_enemy_live = 1,
  va_hud_heroes_json = HEROES_JSON, va_heroes_json = STATES_JSON, va_inbound_total = 2, va_obs_tick = 1, va_seen_TRJ_SW_LANE = 0.4, va_obs_TRJ_SW_LANE = 0.9, va_obs_enemy_TRJ_NW_MUSTER = 0,
  va_obs_TRJ_NW_MUSTER = 0.8, va_tenebrium_bank = 3,
}
_G.PAUSED = false
_G.FRAME = 0
_G.SENT = {}
MODOPTS = { va_campaign = "1" }
_G.Spring = {
  GetModOptions = function() return MODOPTS end,
  -- Like the engine: an unset rules param returns NO values (not nil), so tonumber(f()) throws.
  GetGameRulesParam = function(n) local v = RULES[n]; if v == nil then return end; return v end,
  GetViewGeometry = function() return 1920, 1080 end,
  Echo = function(...) local t = {...}; for i = 1, #t do t[i] = tostring(t[i]) end; print("  [echo] " .. table.concat(t, " ")) end,
  GetGameFrame = function() return FRAME end, GetGameSeconds = function() return FRAME / 30 end,
  IsGUIHidden = function() return false end, IsGamePaused = function() return PAUSED end, GetGameSpeed = function() return 1, 1, PAUSED end,
  SendCommands = function(c) if c == "pause 1" then PAUSED = true elseif c == "pause 0" then PAUSED = false end; SENT[#SENT+1] = c end,
  SendLuaRulesMsg = function(m) SENT[#SENT+1] = m end,
  GetGroundHeight = function() return 10 end, MarkerAddLine = function(...) SENT[#SENT+1] = "line" end, MarkerAddPoint = function() error("no pings allowed") end,
  PlaySoundFile = function() return true end, GetUnitRulesParam = function() return end, GetUnitDefID = function() return nil end,
  ValidUnitID = function(u) return u == 101 or u == 102 end, SelectUnitArray = function(t) SENT[#SENT+1] = "select " .. tostring(t[1]) end,
  SetCameraTarget = function(x, y, z) SENT[#SENT+1] = "cam " .. tostring(x) end, WorldToScreenCoords = function(x, y, z) return 100, 100, 0.5 end,
  GetMyTeamID = function() return 0 end, GetTeamUnits = function() return {} end, GetAllFeatures = function() return {} end,
  GetUnitPosition = function() return 0, 0, 0 end, IsUnitVisible = function() return true end, GetFeatureRulesParam = function() return end,
  ValidFeatureID = function() return false end, GetFeaturePosition = function() return 0, 0, 0 end,
}
_G.UnitDefs = {}
_G.UnitDefNames = { corthud = { humanName = "Thud" }, legrezbot = { humanName = "Rez Bot" } }
_G.WG = {}
_G.GLOBALS = {}
_G.widgetHandler = { RegisterGlobal = function(self, w, name, fn) GLOBALS[name] = fn end, DeregisterGlobal = function() end, AddAction = function() end, RemoveAction = function() end }
_G.os = os
function LOADW(path, name)
  _G.widget = {}
  local fh = assert(io.open(path, "rb")); local src = fh:read("a"); fh:close()
  local f, err = load(src, name)
  if not f then error(err) end
  if f() == false then return false end
  return _G.widget
end
'''

def main():
    st = L.luaL_newstate(); L.luaL_openlibs(st)
    open(os.path.join(HERE, 'fx/files.json'), 'w', encoding='utf-8').write(fx_json)
    open(os.path.join(HERE, 'fx/heroes.json'), 'w').write(heroes_json)
    open(os.path.join(HERE, 'fx/states.json'), 'w').write(states_json)
    rd = lambda n: f'(function() local fh = assert(io.open({json.dumps(os.path.join(HERE, "fx", n))}, "rb")); local s = fh:read("a"); fh:close(); return s end)()'
    pre = prelude.replace("FX_JSON_LUA", json.dumps(os.path.join(INCLUDE, 'va_json.lua'))).replace("FX_JSON", rd('files.json')).replace("HEROES_JSON", rd('heroes.json')).replace("STATES_JSON", rd('states.json'))
    run(st, pre, "prelude")
    widgets = {}
    for w in ('gui_verdance_voice', 'gui_verdance_minimap', 'gui_verdance_sidebar', 'gui_verdance_infil', 'gui_verdance_exfil', 'gui_verdance_hero_tags', 'gui_verdance_tnb_bar'):
        path = os.path.join(WIDGETS, w + '.lua')
        run(st, f"W_{w} = LOADW({json.dumps(path)}, {json.dumps(w)}); if W_{w}.Initialize then W_{w}:Initialize() end; print('init ok {w}')", w)
    import glob
    run(st, "LIVE_OUT = " + json.dumps(os.path.join(HERE, "fx", "live.json")), "live")
    run(st, "WIDGET_PATHS = " + "{" + ",".join(json.dumps(p) for p in sorted(glob.glob(os.path.join(WIDGETS, "gui_verdance_*.lua")))) + "}", "paths")
    script = r'''
local function step(label, fn)
  local ok, err = pcall(fn)
  print((ok and "ok   " or "FAIL ") .. label .. (ok and "" or ("  " .. tostring(err))))
  if not ok then FAILED = true end
end
local mm, sb, inf, ex, vo, ht = W_gui_verdance_minimap, W_gui_verdance_sidebar, W_gui_verdance_infil, W_gui_verdance_exfil, W_gui_verdance_voice, W_gui_verdance_hero_tags
step("pre-game: nothing published yet", function()
  local saved = RULES; RULES = {}
  for _, w in ipairs({ mm, sb, inf, ex, vo, ht }) do
    if w.Update then w:Update() end
    if w.GameFrame then w:GameFrame(0) end
    if w.DrawScreen then w:DrawScreen() end
    if w.DrawWorld then w:DrawWorld() end
    if w.DrawInMiniMap then w:DrawInMiniMap(300, 300) end
    if w.DrawScreenEffects then w:DrawScreenEffects() end
  end
  RULES = saved
end)
step("board shared", function() assert(WG.vaBoard and #WG.vaBoard.zones > 5, "zones " .. tostring(WG.vaBoard and #WG.vaBoard.zones)) end)
step("board roles", function() local b = WG.vaBoard; assert(b.padId == "TRJ_SW_LANE", b.padId); assert(b.objectiveId, "obj"); local px = b:pad(); assert(px == 1578, tostring(px)) end)
step("believed", function() local s, c, f = WG.vaBoard:believed("TRJ_NW_MUSTER"); assert(s == "held" and f == "armada", s .. " " .. tostring(f)) end)
step("sentence", function() print("    " .. WG.vaBoard:sentence("TRJ_NW_MUSTER")); print("    " .. WG.vaBoard:sentence("TRJ_SE_MUSTER")) end)
-- infil: holds pause, draws, Enter begins
step("infil update (pause hammer)", function() inf:Update(); assert(PAUSED, "not paused"); inf:Update() end)
step("infil draw", function() inf:DrawScreen(); assert(CALLS.text > 20, "little drawn " .. CALLS.text) end)
step("infil modal fences sidebar", function() assert(WG.vaExfilModal == true); sb:DrawScreen(); vo:DrawScreen() end)
step("infil Enter closes the card; the field stays paused", function() assert(inf:KeyPress(13)); assert(PAUSED, "Enter unpaused the game"); assert(WG.vaSortieBegan == true); assert(WG.vaExfilModal == false); PAUSED = false end)
-- sidebar after begin
FRAME = 400
step("sidebar poll+route", function() sb:GameFrame(400); assert(WG.vaRoute and WG.vaRoute.stage == "push", tostring(WG.vaRoute and WG.vaRoute.stage)); assert(WG.vaHeroes and #WG.vaHeroes == 4, "heroes " .. tostring(WG.vaHeroes and #WG.vaHeroes)) end)
step("route painted once", function() local n = 0; for _, s in ipairs(SENT) do if s == "line" then n = n + 1 end end; assert(n == 1, "lines " .. n); sb:GameFrame(430); n = 0; for _, s in ipairs(SENT) do if s == "line" then n = n + 1 end end; assert(n == 1, "repainted") end)
step("sidebar draw", function() CALLS.text = 0; sb:DrawScreen(); assert(CALLS.text > 15, "little drawn " .. CALLS.text) end)
step("minimap draw", function() mm:Update(); mm:DrawInMiniMap(300, 300); mm:DrawWorld() end)
-- Issue #14: every zone the exfil gadget names an extraction point (va_lift_zones, read off its safe
-- rule) is outlined on the ground; the pad keeps its own ring; a zone taken joins, a zone lost leaves.
step("every zone we control is outlined on the ground (#14)", function()
  local b = WG.vaBoard
  local function outlines() mm:Update(); mm:DrawWorld(); return table.concat(WG.vaHeldOutlines(), ",") end
  RULES.va_lift_zones = "TRJ_NW_MUSTER," .. b.padId .. ",NOT_A_ZONE"
  assert(outlines() == "TRJ_NW_MUSTER", "owned ground, not the pad, not a zone off the map: " .. outlines())
  local pad = b:groundOutlineIds(); assert(pad == "TRJ_SW_LANE", tostring(pad))
  local before = CALLS.vertex
  RULES.va_lift_zones = "TRJ_SE_MUSTER,TRJ_NW_MUSTER"
  assert(outlines() == "TRJ_NW_MUSTER,TRJ_SE_MUSTER", "a zone taken mid-fight joins: " .. outlines())
  assert(CALLS.vertex > before, "the new outline was drawn")
  RULES.va_lift_zones = "TRJ_SE_MUSTER"
  assert(outlines() == "TRJ_SE_MUSTER", "a zone lost leaves: " .. outlines())
  RULES.va_lift_zones = nil
  assert(outlines() == "", "nothing held but the pad: no outlines")
end)
-- Issue #34: the outlines say what they mean. Once a sortie, the first time ground besides the pad
-- is outlined, a boxed Ketha prompt says it is safe to extract; the pad alone says nothing.
step("outlined ground is said to be safe to extract, once (#34)", function()
  local said, echoed = {}, {}
  local realSay, realEcho = WG.vaVoice.say, Spring.Echo
  WG.vaVoice.say = function(who, text, sec, acc, amb, tag, boxed)
    if tag == "lift_zone_cue" then said[#said + 1] = { who = who, text = text, ambient = amb, boxed = boxed } end
    return realSay(who, text, sec, acc, amb, tag, boxed)
  end
  Spring.Echo = function(s, ...) if tostring(s):find("^VA_UI_LIFT_ZONE_CUE") then echoed[#echoed + 1] = s end; return realEcho(s, ...) end
  local function scan(list) RULES.va_lift_zones = list; mm:Update(); FRAME = FRAME + 60; sb:GameFrame(FRAME) end
  scan(nil)
  scan(WG.vaBoard.padId .. ",NOT_A_ZONE")
  assert(#said == 0, "fired with only the pad outlined")
  WG.vaSortieBegan = false; scan("TRJ_NW_MUSTER")
  assert(#said == 0, "fired before the drop began")
  WG.vaSortieBegan = true; scan("TRJ_SE_MUSTER," .. WG.vaBoard.padId .. ",NOT_A_ZONE,TRJ_NW_MUSTER")
  scan(nil); scan("TRJ_NW_MUSTER")
  WG.vaVoice.say, Spring.Echo = realSay, realEcho
  assert(#said == 1, "once a sortie, not " .. #said)
  assert(said[1].who == "Ketha" and said[1].boxed and not said[1].ambient, "a boxed Ketha prompt that is never dropped")
  assert(said[1].text:find("Outlined ground is safe to extract", 1, true), said[1].text)
  assert(echoed[1] == "VA_UI_LIFT_ZONE_CUE zones=TRJ_NW_MUSTER,TRJ_SE_MUSTER", "cued off the outlined zones: " .. tostring(echoed[1]))
  RULES.va_lift_zones = nil; mm:Update()
end)
step("voice draw", function() WG.vaVoice.say("Ketha", "Test line", 5); vo:DrawScreen() end)
step("hero tags", function() ht:GameFrame(30); ht:DrawScreenEffects() end)
-- hero card click: find rect
step("hero card click/dblclick", function()
  sb:DrawScreen()
  local hit = false
  -- probe a grid of points on the right rail for a hero rect
  for y = 1000, 100, -4 do
    if sb:MousePress(1800, y, 1) then hit = true end
  end
  assert(hit, "no hero rect hit")
  local sel = false; for _, s in ipairs(SENT) do if s:find("^select") then sel = true end end
  assert(sel, "no select")
end)
step("extract press", function()
  sb:DrawScreen()
  local pressed = false
  for y = 1000, 20, -3 do
    local before = #SENT
    sb:MousePress(1850, y, 1)
    if SENT[#SENT] == "VA_CMD:manifest" then pressed = true; break end
  end
  assert(pressed, "EXTRACT not found")
end)
-- exfil manifest
local manifest = [[{"schema":"verdance-manifest/1","pad":{"zoneId":"TRJ_SW_LANE","label":"Southwest Lane","x":1578,"z":6357,"radius":560},
 "destinations":[{"id":"home","label":"Back to camp","kind":"camp"},{"id":"TRJ_NW_MUSTER","label":"Northwest Muster","mapId":"the_rock_jungle","kind":"link"}],
 "going":{"heroes":[{"heroId":"vane","name":"Vane"}],"units":{"corthud":4},"unitCount":4},
 "staying":{"heroes":[{"heroId":"grath","name":"Grath","zoneId":"]] .. WG.vaBoard.objectiveId .. [["}],"units":{"TRJ_NW_MUSTER":3},"unitCount":3,"structures":{"TRJ_SW_LANE":{"count":2,"metal":400}},"structureCount":2},
 "enemyOnPad":1,"seen":{"TRJ_SW_LANE":0.9,"TRJ_NW_MUSTER":0.8},"tenebrium":3}]]
-- the exfil gadget posts the manifest as rules params; the widget opens on a new seq
local function postManifest() RULES.va_manifest_json = manifest; RULES.va_manifest_seq = (RULES.va_manifest_seq or 0) + 1; ex:Update() end
step("exfil manifest open (rules params)", function() postManifest(); assert(WG.vaExfilModal and PAUSED) end)
step("exfil draw", function() CALLS.text = 0; ex:DrawScreen(); assert(CALLS.text > 20, "little drawn " .. CALLS.text) end)
step("exfil dest keys", function() ex:KeyPress(275); ex:DrawScreen(); ex:KeyPress(276) end)
step("exfil esc then enter", function() ex:KeyPress(27); assert(not WG.vaExfilModal); postManifest(); ex:KeyPress(13); assert(SENT[#SENT] == "VA_CMD:extract:home", SENT[#SENT]); assert(PAUSED, "confirming the lift unpaused the game"); ex:DrawScreen() end)
step("the job's gauge, per kind of job", function()
  WG.vaExfilModal = false
  local function gauge() FRAME = FRAME + 60; sb:GameFrame(FRAME); return WG.vaRail.gauges[1] and WG.vaRail.gauges[1].label or "" end
  RULES.va_objective_complete = 0; RULES.va_objective_failed = 0
  RULES.va_capture_mode = 1; RULES.va_capture_phase = "clear"; RULES.va_pocket_clear_need = 3
  assert(gauge() == "clear 2 / 3", gauge())
  RULES.va_capture_phase = "hold"; RULES.va_zone_hold = 300; RULES.va_zone_hold_need = 900; RULES.va_zone_hold_contested = 1
  assert(gauge() == "hold 10s / 30s · contested", gauge()); RULES.va_zone_hold_contested = 0
  -- a stopped clock says why: not there in strength (mission 1 on stock BAR, 2026-11-02)
  RULES.va_zone_hold = 0; RULES.va_claim_value = 600; RULES.va_claim_need = 1501
  assert(gauge() == "hold 0s / 30s · waiting for presence", gauge())
  RULES.va_claim_value = 1800
  assert(gauge() == "hold 0s / 30s", gauge())
  RULES.va_claim_value = 0; RULES.va_claim_need = 0
  RULES.va_capture_mode = 0; RULES.va_zone_hold = 0
  RULES.va_gate_state = "frame"; RULES.va_gate_built = 0.4
  assert(gauge() == "build the gate 40%", gauge())
  RULES.va_gate_state = "unpowered"; RULES.va_gate_afus = 2; RULES.va_gate_afus_need = 4
  assert(gauge() == "power 2 / 4 fusions", gauge())
  RULES.va_gate_power = 640; RULES.va_gate_power_need = 1500
  assert(gauge() == "power 640 / 1500 energy", gauge())
  RULES.va_gate_power = nil; RULES.va_gate_power_need = nil
  RULES.va_gate_state = "charging"; RULES.va_gate_charge = 0.5
  assert(gauge() == "charging 50%", gauge())
  RULES.va_gate_state = "open"; RULES.va_gate_ported = 1
  assert(gauge():find("1 through"), gauge())
  RULES.va_gate_state = nil
  assert(gauge() == "targets 2 / 5", gauge())
  RULES.va_purge_armed = 1; RULES.va_purge_left = 7
  gauge()
  local side = WG.vaRail.gauges[#WG.vaRail.gauges].label
  assert(side == "purge · 7 enemies left", side)
  RULES.va_purge_armed = 0
  CALLS.text = 0; sb:DrawScreen(); assert(CALLS.text > 15, "rail not drawn")
end)
step("the rail says itself in one line", function()
  local s = WG.vaRail.sentence
  print("    " .. s)
  assert(s:find("targets 2 / 5", 1, true) and s:find("EXTRACT", 1, true), s)
end)
step("verbs: one name for a key, a click and the rig", function()
  assert(WG.vaVerbs.extract and WG.vaVerbs.begin and WG.vaVerbs.confirm and WG.vaVerbs.back, "missing verbs")
  WG.vaExfilModal = false; WG.vaSortieBegan = true
  local before = #SENT
  assert(sb:TextCommand("vaextract")); assert(SENT[#SENT] == "VA_CMD:manifest" and #SENT == before + 1, tostring(SENT[#SENT]))
end)
-- Playtest 2026-11-13 (#19): "we need some sort of like voice line telling us to extract". Once the
-- required work is done the rail cues extraction once: the recorded line when it ships, BAR's beep6
-- as the placeholder until then, and a boxed Ketha prompt.
-- The recorded line's slot (#27). The harness decides what is in it, whatever the repo holds.
local VO = "sounds/va/ketha_extract.ogg"
-- A stand-in, not audio and not a recorded line: only the Ogg page magic. The engine is a stub here.
local VO_FIXTURE = "OggS" .. string.rep("\0", 24)
-- Fire the cue twice with `file` in the slot (nil = no file) and the engine answering `answer` for
-- it (a function may raise). BAR's own sounds always play.
local function cueRun(file, answer, fire)
  local r = { tried = {}, beeps = 0, said = {}, logs = {} }
  local real = { VFS.FileExists, VFS.LoadFile, Spring.PlaySoundFile, Spring.Echo, WG.vaVoice.say }
  VFS.FileExists = function(p) if p == VO then return file ~= nil end; return real[1](p) end
  VFS.LoadFile = function(p) if p == VO then return file end; return real[2](p) end
  Spring.PlaySoundFile = function(f)
    f = tostring(f); r.tried[#r.tried + 1] = f
    if f == VO then if type(answer) == "function" then return answer() end; return answer end
    if f:find("beep6", 1, true) then r.beeps = r.beeps + 1 end
    return true
  end
  Spring.Echo = function(s) if tostring(s):find("VA_UI_EXTRACT_CUE", 1, true) then r.logs[#r.logs + 1] = s end end
  WG.vaVoice.say = function(who, text, sec, acc, amb, tag, boxed) r.said[#r.said + 1] = { who = who, text = text, tag = tag, boxed = boxed }; return real[5](who, text, sec, acc, amb, tag, boxed) end
  local ok, err = pcall(function() fire(); fire() end)
  VFS.FileExists, VFS.LoadFile, Spring.PlaySoundFile, Spring.Echo, WG.vaVoice.say = table.unpack(real, 1, 5)
  assert(ok, err)
  local p = r.said[1]
  assert(#r.said == 1 and p.who == "Ketha" and p.text:find("EXTRACT", 1, true) and p.boxed, "one boxed Ketha prompt, not " .. #r.said)
  assert(#r.logs == 1, "one cue log, not " .. #r.logs)
  return r
end
local function placeholder(r, what)
  assert(r.beeps == 1, what .. ": beep6 once, not " .. r.beeps)
  assert(r.logs[1] == "VA_UI_EXTRACT_CUE vo=placeholder:beep6", what .. ": " .. r.logs[1])
end
step("extraction cue: a sound and a Ketha prompt, once (#19)", function()
  local r = cueRun(nil, false, function() GLOBALS.VerdanceMissionEvent("all_objectives_complete", "x") end)
  placeholder(r, "no recording")
  for _, f in ipairs(r.tried) do assert(f ~= VO, "a missing file is not handed to the engine") end
end)
step("extraction cue: each slot state plays one sound (#27)", function()
  local path
  for _, n in ipairs(WIDGET_PATHS) do if n:find("gui_verdance_sidebar.lua", 1, true) then path = n end end
  local saved = WG.vaExtractCue
  -- the cue is once per widget load, so each case loads its own rail
  local function case(file, answer)
    LOADW(path, "sidebar_cue")
    return cueRun(file, answer, function() WG.vaExtractCue() end)
  end
  local r = case(VO_FIXTURE, true)
  assert(#r.tried == 1 and r.tried[1] == VO, "the recorded line alone: " .. table.concat(r.tried, ","))
  assert(r.beeps == 0, "no beep6 over the recorded line")
  assert(r.logs[1] == "VA_UI_EXTRACT_CUE vo=" .. VO, r.logs[1])
  for what, answer in pairs({ ["play false"] = false, ["play 0"] = 0, ["play error"] = function() error("bad ogg") end, ["play nothing"] = function() end }) do
    r = case(VO_FIXTURE, answer)
    assert(r.tried[1] == VO, what .. ": tries the recorded line first: " .. tostring(r.tried[1]))
    placeholder(r, what)
  end
  for what, file in pairs({ ["0-byte file"] = "", ["not an ogg"] = "placeholder" }) do
    r = case(file, true)
    placeholder(r, what)
    for _, f in ipairs(r.tried) do assert(f ~= VO, what .. " is not handed to the engine") end
  end
  placeholder(case(nil, true), "missing file")
  WG.vaExtractCue = saved
end)
step("sortie over", function() RULES.va_terminal = 1; RULES.va_status = "extracted"; ex:Update(); ex:DrawScreen(); GLOBALS.VerdanceMissionEvent("sortie_over", "extracted"); sb:DrawScreen(); mm:DrawWorld() end)
step("mission events", function() RULES.va_terminal = 0; GLOBALS.VerdanceMissionEvent("objective_complete", "x"); GLOBALS.VerdanceHeroEvent("down", "grath", "Grath", 0, 1, 2); GLOBALS.VerdanceBeat("bark", "Ketha", "ambient line", 5); GLOBALS.VerdanceBeat("wave_warning", 1, 2, 3, "north"); GLOBALS.VerdanceVetRank(101, "green", "hardened", 1, 2, 3, "m"); vo:DrawScreen() end)
step("infil reopen", function() inf:TextCommand("vabrief"); inf:DrawScreen(); inf:KeyPress(13) end)
step("live report written for the hub", function()
  WG.vaLivePath = LIVE_OUT
  RULES.va_obs_tick = (RULES.va_obs_tick or 0) + 1; mm:Update()
  local fh = assert(io.open(LIVE_OUT, "rb"), "no live.json"); local raw = fh:read("a"); fh:close()
  local d = json_decode(raw)
  assert(d.schema == "verdance-live/1", "schema")
  assert(d.padZoneId == "TRJ_SW_LANE", tostring(d.padZoneId))
  assert(d.zones.TRJ_NW_MUSTER and d.zones.TRJ_NW_MUSTER.eta == 0.8, raw:sub(1, 300))
  assert(#d.heroes >= 2 and d.pad.people == 1, "heroes/pad")
end)
step("plain BAR skirmish: every Verdance widget stands down", function()
  MODOPTS = {}
  for _, n in ipairs(WIDGET_PATHS) do assert(LOADW(n, n) == false, n .. " loaded outside a hub match") end
  MODOPTS = { va_campaign = "1" }
end)
step("tnb chip draws beside the metal bar", function()
  WG["topbar"] = { GetPosition = function() return { 400, 1040, 1920, 1080, 1 } end }
  RULES.va_tenebrium_bank = 7; W_gui_verdance_tnb_bar:GameFrame(60); local before = CALLS.text
  W_gui_verdance_tnb_bar:DrawScreen(); assert(CALLS.text > before, "no number drawn")
  WG["topbar"] = nil; W_gui_verdance_tnb_bar:DrawScreen()
end)
-- Playtest 2026-11-13 (#17): "The raptor bar should get moved slightly over to the side." On raptor
-- ground the rail drags BAR's Raptor Stats Panel (a stand-in with BAR's placement and drag code) left,
-- clear of the rail, and keeps its own place at the top. Where it can't (#35), the rail stands aside.
local function raptorPanel(vx, vy)
  local panel = { enabled = true, moving = false }
  local function updatePos(x, y) panel.x1 = math.min(vx * 0.94 - panel.w / 2, x); panel.y1 = math.min(vy * 0.89 - panel.h / 2, y) end
  function panel.place(w, h) vx, vy = w, h; local s = 0.75 + w * h / 1e7; panel.w, panel.h = 300 * s, 210 * s; updatePos(w - 320, h - 300) end
  panel.place(vx, vy)
  function panel:MousePress(x, y) if self.enabled and x > self.x1 and x < self.x1 + self.w and y > self.y1 and y < self.y1 + self.h then self.moving = true; return true end return false end
  function panel:MouseMove(x, y, dx, dy) if self.enabled and self.moving then updatePos(self.x1 + dx, self.y1 + dy) end end
  function panel:MouseRelease() self.moving = false end
  return panel
end

-- A fresh rail on raptor ground at a view size; body(rail, view, tick, draw, log) runs with the stubs in.
local function onRaptorGround(vx, vy, find, body)
  local view = { vx, vy }
  local teams, luaAI, geometry, echo = Spring.GetTeamList, Spring.GetTeamLuaAI, Spring.GetViewGeometry, Spring.Echo
  local findWidget, modal = widgetHandler.FindWidget, WG.vaExfilModal
  local terminal = RULES.va_terminal
  local log = {}
  Spring.GetTeamList = function() return { 0, 1 } end
  Spring.GetTeamLuaAI = function(t) return t == 1 and "RaptorsAI" or "" end
  Spring.GetViewGeometry = function() return view[1], view[2] end
  Spring.Echo = function(m) if tostring(m):find("VA_UI_RAPTOR_PANEL", 1, true) then log[#log + 1] = tostring(m) end echo(m) end
  widgetHandler.FindWidget = find
  WG.vaExfilModal, RULES.va_terminal = false, 0
  local ok, err = pcall(function()
    local path
    for _, n in ipairs(WIDGET_PATHS) do if n:find("gui_verdance_sidebar.lua", 1, true) then path = n end end
    local rail = LOADW(path, "sidebar_raptor")
    rail:Initialize()
    rail:GameFrame(60)
    local function tick(n) for _ = 1, n or 1 do rail:Update(1) end end
    local function draw() rail:DrawScreen(); local b = assert(WG.vaRail.box, "rail not drawn"); return { x1 = b[1], y1 = b[2], x2 = b[3], y2 = b[4] } end
    body(rail, view, tick, draw, log)
    rail:Shutdown()
  end)
  Spring.GetTeamList, Spring.GetTeamLuaAI, Spring.GetViewGeometry, Spring.Echo = teams, luaAI, geometry, echo
  widgetHandler.FindWidget, WG.vaExfilModal, RULES.va_terminal = findWidget, modal, terminal
  if not ok then error(err, 0) end
end

local function apart(panel, box, what)
  local hit = panel.x1 < box.x2 and panel.x1 + panel.w > box.x1 and panel.y1 < box.y2 and panel.y1 + panel.h > box.y1
  assert(not hit, what .. ": panel " .. panel.x1 .. ".." .. (panel.x1 + panel.w) .. " under rail " .. box.x1 .. ".." .. box.x2)
end
local function atTop(box, vx, vy, what) assert(box.x2 == vx - 10 and box.x1 == vx - 282 and box.y2 == vy - 88, what .. ": rail not in its corner: " .. box.x1 .. ".." .. box.x2 .. " top " .. box.y2) end
local function aside(box, vx, vy, what) assert(box.x2 < vx - 10 and box.x1 >= 0 and box.y2 == vy - 88, what .. ": rail not aside at full height: " .. box.x1 .. ".." .. box.x2 .. " top " .. box.y2) end
local function logged(log, part) local n = 0; for _, m in ipairs(log) do if m:find(part, 1, true) then n = n + 1 end end return n end
local function named(panel) return function(_, name) if name == "Raptor Stats Panel" then return panel end end end
local VIEWS = { { 1920, 1080 }, { 1280, 720 }, { 2560, 1440 }, { 1024, 768 } }

step("raptor panel is moved clear of the rail (#17)", function()
  for _, v in ipairs(VIEWS) do
    local vx, vy = v[1], v[2]
    local what = vx .. "x" .. vy
    local panel = raptorPanel(vx, vy)
    local before = panel.x1
    assert(before + panel.w > vx - 282, what .. ": the stand-in starts overlapping the rail, as in the playtest")
    if vy == 720 then assert(panel.y1 == vy - 300, "the short view is one where vsy - 300 wins") end
    onRaptorGround(vx, vy, named(panel), function(_, _, tick, draw, log)
      apart(panel, draw(), what .. " before the first look")
      tick(3)
      assert(panel.x1 < before, what .. ": panel not moved: " .. tostring(panel.x1))
      assert(panel.x1 + panel.w <= vx - 290, what .. ": panel still under the rail: right edge " .. tostring(panel.x1 + panel.w))
      assert(not panel.moving, "the drag was released")
      local box = draw(); atTop(box, vx, vy, what); apart(panel, box, what)
      assert(logged(log, "moved left") == 1, what .. ": one nudge logged, not " .. logged(log, "moved left"))
    end)
  end
end)
step("no raptor panel: the rail stays at the top (#35)", function()
  for _, v in ipairs(VIEWS) do
    onRaptorGround(v[1], v[2], function() end, function(_, _, tick, draw, log)
      atTop(draw(), v[1], v[2], "before the first look"); tick(3); atTop(draw(), v[1], v[2], "after")
      assert(logged(log, "not found") == 1, "said once")
    end)
  end
end)
step("the raptor panel arrives late, is made anew, or the view changes (#35)", function()
  local panel
  onRaptorGround(1920, 1080, function() return panel end, function(rail, view, tick, draw, log)
    local function check(what, vx, vy)
      apart(panel, draw(), what .. ", before a look")
      tick()
      local box = draw(); atTop(box, vx, vy, what); apart(panel, box, what)
    end
    tick(2); atTop(draw(), 1920, 1080, "not loaded yet")
    panel = raptorPanel(1920, 1080); check("loads late", 1920, 1080)
    panel = raptorPanel(1920, 1080); check("made anew in BAR's spot", 1920, 1080)
    view[1], view[2] = 1280, 720; panel.place(1280, 720); rail:ViewResize(1280, 720); check("resized", 1280, 720)
    panel.place(1280, 720); tick()   -- same widget, same view, put back: caught at the next look
    local box = draw(); atTop(box, 1280, 720, "put back"); apart(panel, box, "put back")
    assert(logged(log, "moved left") == 4, "each nudge logged: " .. logged(log, "moved left"))
  end)
end)
step("a raptor panel that will not move: the rail stands aside (#35)", function()
  for _, v in ipairs(VIEWS) do
    local vx, vy = v[1], v[2]
    local deaf = raptorPanel(vx, vy); deaf.enabled = false                 -- takes no input
    local stuck = raptorPanel(vx, vy); stuck.MouseMove = function() end    -- grabs, never moves
    local off = raptorPanel(vx, vy); off.x1 = off.x1 - 60; off.MouseMove = function() end   -- stuck off BAR's spot
    for name, panel in pairs({ deaf = deaf, stuck = stuck, off = off }) do
      local what = vx .. "x" .. vy .. " " .. name
      local x1 = panel.x1
      onRaptorGround(vx, vy, named(panel), function(_, _, tick, draw, log)
        tick(6)
        local box = draw(); aside(box, vx, vy, what); apart(panel, box, what)
        assert(panel.x1 == x1 and not panel.moving, what .. ": panel disturbed")
        assert(logged(log, "fallback") == 1 and logged(log, "moved left") == 0, what .. ": one fallback line")
      end)
    end
  end
end)
step("a raptor panel that keeps coming back is not fought for ever (#35)", function()
  local panel = raptorPanel(1920, 1080)
  onRaptorGround(1920, 1080, named(panel), function(_, _, tick, draw, log)
    for _ = 1, 6 do tick(); panel.place(1920, 1080) end
    assert(logged(log, "moved left") == 3 and logged(log, "fallback") == 1, "nudges " .. logged(log, "moved left"))
    local box = draw(); aside(box, 1920, 1080, "coming back"); apart(panel, box, "coming back")
  end)
end)
step("the raptor panel is found by its file, and left alone under a held mouse button (#35)", function()
  local panel = raptorPanel(1920, 1080); panel.whInfo = { basename = "gui_raptorstatspanel.lua" }
  local x1 = panel.x1
  widgetHandler.widgets = { panel }
  Spring.GetMouseState = function() return 0, 0, true end
  local ok, err = pcall(onRaptorGround, 1920, 1080, function() end, function(_, _, tick, draw)
    tick(2); assert(panel.x1 == x1, "moved while the button was down"); apart(panel, draw(), "button down")
    Spring.GetMouseState = nil
    tick(); local box = draw(); atTop(box, 1920, 1080, "by file"); apart(panel, box, "by file")
  end)
  widgetHandler.widgets, Spring.GetMouseState = nil, nil
  if not ok then error(err, 0) end
end)
step("every Verdance widget that registers globals asks for the real handler", function()
  for _, n in ipairs(WIDGET_PATHS) do
    local fh = assert(io.open(n, "rb")); local src = fh:read("a"); fh:close()
    if src:find("widgetHandler:RegisterGlobal(widget", 1, true) then
      assert(src:find("handler = true", 1, true), n .. ": RegisterGlobal(widget, ...) needs handler = true (the proxy takes name, value)")
    end
  end
end)
-- Issue #82: a long bark wraps to two rows inside its frame, and the stack spaces blocks by their real heights.
step("long barks wrap inside the voice frame", function()
  FRAME = 9000   -- anything earlier has expired
  local long = "They're down. Cover the wreck. The roll waits for nobody's permission but mine, and I'm not giving it."
  assert(#long >= 100, "the fixture is the long hero_down line")
  WG.vaVoice.say("Ketha", "Short one.", 600)
  WG.vaVoice.say("Ketha", long, 600)
  WG.vaVoice.say("Ketha", "Another short one.", 600)
  local texts, rects = {}, {}
  local gt, gr = gl.Text, gl.Rect
  gl.Text = function(str, x, y, ...) texts[#texts + 1] = { s = str, x = x, y = y }; return gt(str, x, y, ...) end
  gl.Rect = function(x1, y1, x2, y2) rects[#rects + 1] = { x1, y1, x2, y2 }; return gr(x1, y1, x2, y2) end
  local ok, err = pcall(function() vo:DrawScreen() end)
  gl.Text, gl.Rect = gt, gr
  assert(ok, err)
  local blocks = {}   -- the frames: the 560 px wide panels
  for _, r in ipairs(rects) do if math.abs((r[3] - r[1]) - 560) < 0.01 then blocks[#blocks + 1] = r end end
  assert(#blocks == 3, "three framed lines, got " .. #blocks)
  table.sort(blocks, function(a, b) return a[2] < b[2] end)
  for i = 2, #blocks do assert(blocks[i][2] >= blocks[i - 1][4], "block " .. i .. " overlaps the one below it") end
  local rows = {}
  for _, t in ipairs(texts) do if t.s:find("They're down", 1, true) or t.s:find("not giving it", 1, true) then rows[#rows + 1] = t end end
  assert(#rows == 2, "the long line is two rows, got " .. #rows)
  assert(rows[1].s:find("They're down", 1, true) and rows[2].s:find("not giving it", 1, true) and not rows[2].s:find("…", 1, true), rows[1].s .. " / " .. rows[2].s)
  local frame
  for _, b in ipairs(blocks) do if rows[1].y < b[4] and rows[1].y > b[2] then frame = b end end
  assert(frame, "row one is inside a block")
  assert(rows[2].y > frame[2] and rows[2].y < frame[4], "row two is inside the same block")
  assert(frame[4] - frame[2] > 42, "the long line's frame grew")
  for _, b in ipairs(blocks) do if b ~= frame then assert(b[4] - b[2] == 42, "a one-line bark keeps its 42 px frame") end end
end)
print(FAILED and "HARNESS FAILED" or "HARNESS PASSED")
'''
    run(st, script, "script")

if __name__ == '__main__':
    main()
