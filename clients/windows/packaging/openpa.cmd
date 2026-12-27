@echo off
rem Open PA (the Start menu entry): say what the preview does, then let the
rem Windows client ask for tasks (openpa-windows --ask) and run each one in
rem its default mode, dry-run: nothing is clicked or typed. The client starts
rem the bundled brain unless one already answers, and gives it its owner
rem token on stdin: this script never holds the token (other programs of this
rem user can read a process's environment).
setlocal EnableExtensions DisableDelayedExpansion
rem Options given here would be dropped without a word: say so instead.
if not "%~1"=="" goto no_options
title Open PA
set "HERE=%~dp0"
set "CLIENT=%HERE%bin\openpa-windows.exe"

echo Windows preview: Open PA plans each task and shows what it would do.
echo It does not click or type yet.
echo.

rem An ERRORLEVEL variable in the environment would hide the real code, and an
rem owner token left there from elsewhere would make the client refuse every brain.
set "ERRORLEVEL="
set "OPENPA_OWNER_TOKEN="
set "OPENPA_OWNER_BRAIN="
if not exist "%CLIENT%" goto no_client
"%CLIENT%" --ask
set "CODE=%errorlevel%"
if "%CODE%"=="0" exit /b 0
rem 3: another Open PA's brain answers and serves only the Open PA that
rem started it. 1: the client has said why. Any other code (2, 4 and up, or
rem negative when Windows cannot load or stops the client): the client failed.
if "%CODE%"=="3" goto other_openpa
if "%CODE%"=="1" goto stop
echo Open PA cannot start: the Windows client exited with code %CODE%:
echo   "%CLIENT%"
echo Run that file in a terminal to see the error, or reinstall Open PA.
if not "%CODE%"=="1073751882" goto stop
echo Windows may have blocked it: Smart App Control stops programs that are
echo not signed, and reinstalling does not change that.
goto stop

:no_options
echo openpa.cmd takes no options: it asks for each task. For options use
echo openpa, openpa-windows or openpa-brain.cmd (each with --help).
exit /b 2

:other_openpa
echo Open PA is already running: its brain serves only the Open PA that
echo started it. Close the other Open PA window, then start Open PA again.
goto stop

:no_client
echo Open PA cannot start: the Windows client is missing:
echo   "%CLIENT%"
echo Reinstall Open PA to put it back.

:stop
pause
exit /b 1
