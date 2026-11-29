@echo off
setlocal
call "%~dp0_env.bat"
if errorlevel 1 (
  pause
  exit /b 1
)
echo.
echo  ============================================================
echo   VERDANCE'S ASHES  -  PLAY
echo   The green is dying. Ashwalkers hold the line.
echo  ============================================================
echo.
echo  Kernel + war map + BAR bridge. Leave this window open while you play.
echo  This workspace is the Drop path: every Drop copies mod\VerdanceAshes.sdd
echo  from here into BAR's data\games and launches the sortie.
echo  First time: PLAY runs SETUP for you if the campaign is not set up yet.
echo  You can still run SETUP.bat yourself. RESET.bat starts the campaign over.
echo.
"%VERDANCE_PY%" -m verdance_kernel launch --workspace "%VERDANCE_ROOT%"
set ERR=%ERRORLEVEL%
if %ERR% neq 0 (
  echo.
  echo  PLAY did not start the war map. Exit code: %ERR%.
  echo  The lines above say why. A copy is in logs\play_*.txt in this folder.
  echo  If SETUP could not find BAR, run SETUP.bat (it can ask for the path),
  echo  then PLAY.bat again.
  pause
  exit /b %ERR%
)
exit /b 0
