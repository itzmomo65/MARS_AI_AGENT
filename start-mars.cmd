@echo off
rem Always start from the Mars folder so your saved voice and history are found.
cd /d "%~dp0"
set MARS_VOICE_ENABLED=true
set MARS_LOCAL_MODEL=qwen3.5:4b
rem Speech language. Remove the next line if you speak to MARS in another language.
set MARS_STT_LANGUAGE=en
rem Show your words while you are still speaking.
set MARS_VOICE_LIVE_WORDS=1
python -m mars.desktop.launcher --hands-free
pause
