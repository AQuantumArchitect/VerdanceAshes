# Voice slot: `sounds/va/`

Recorded lines go here. No recording ships yet.

## The extract cue

| | |
|---|---|
| File name | `ketha_extract.ogg`, exactly, all lowercase |
| Format | Ogg Vorbis |
| Plays | once a match, when the required work is done, on the UI channel |
| The prompt on screen | "Extraction's open. Load the pad, then press EXTRACT." The wording varies a little with what finished the job. |

When the recording exists, drop it in this folder. No code changes. A build or install that
copies the mod (`scripts/ship.ps1`, `scripts/install_mod_archive.ps1`) copies this folder with it.
An install that is already a copy needs `SETUP.bat` or a new Drop to pick the file up.

Until then BAR's `beep6` is the shipping fallback. The cue also falls back to it when the file is
empty, doesn't start with the Ogg header, or the engine says it didn't play. The boxed Ketha
prompt shows either way. The log says which one played:

    VA_UI_EXTRACT_CUE vo=sounds/va/ketha_extract.ogg
    VA_UI_EXTRACT_CUE vo=placeholder:beep6

Don't put a stand-in or test file under this name: the game would play it instead of the beep.
