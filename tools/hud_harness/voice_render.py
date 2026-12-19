#!/usr/bin/env python3
"""Render the voice stack with the long hero_down bark between two short lines (issue #82) to a PNG.
Usage: python3 voice_render.py [out.png]   (recorded gl calls, DejaVu Sans: approximate, as render.py)"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harness as H
import render as R

st = H.L.luaL_newstate(); H.L.luaL_openlibs(st)
open(os.path.join(HERE, 'fx/files.json'), 'w', encoding='utf-8').write(H.fx_json)
open(os.path.join(HERE, 'fx/heroes.json'), 'w').write(H.heroes_json)
open(os.path.join(HERE, 'fx/states.json'), 'w').write(H.states_json)
rd = lambda n: f'(function() local fh = assert(io.open({json.dumps(os.path.join(HERE, "fx", n))}, "rb")); local s = fh:read("a"); fh:close(); return s end)()'
pre = H.prelude.replace("FX_JSON_LUA", json.dumps(os.path.join(H.INCLUDE, 'va_json.lua'))).replace("FX_JSON", rd('files.json')).replace("HEROES_JSON", rd('heroes.json')).replace("STATES_JSON", rd('states.json'))
H.run(st, pre, "prelude")
H.run(st, R.RECORDER, "recorder")
out = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "out", "voice_wrap.png"))
os.makedirs(os.path.dirname(out), exist_ok=True)
js = out[:-4] + ".json"
H.run(st, f"W = LOADW({json.dumps(os.path.join(H.WIDGETS, 'gui_verdance_voice.lua'))}, 'voice'); W:Initialize()", "voice")
H.run(st, f'''
FRAME = 9000
WG.vaVoice.say("Ketha", "Short one.", 600)
WG.vaVoice.say("Ketha", "They're down. Cover the wreck. The roll waits for nobody's permission but mine, and I'm not giving it.", 600)
WG.vaVoice.say("Yeva", "Another short one.", 600)
W:DrawScreen()
DUMP({json.dumps(js)})''', "scene")
R.render(js, out)
os.remove(js)
