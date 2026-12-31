@echo off
rem Downloads the two natural voices once: a male one for MARS, a female one for FRIDAY.
cd /d "%~dp0"
python -m pip install --upgrade piper-tts sounddevice
if errorlevel 1 goto failed
python -m piper.download_voices en_US-ryan-high en_US-amy-medium --download-dir "%LOCALAPPDATA%\MARS\models\piper"
if errorlevel 1 goto failed
echo.
echo Done. Close MARS and start it again to hear the new voices.
pause
exit /b
:failed
echo.
echo That did not work. Copy the lines above and send them for help.
pause
