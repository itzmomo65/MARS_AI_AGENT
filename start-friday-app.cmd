@echo off
rem MARS in its own Rust (Tauri) window. start-mars.cmd still works as before.
cd /d "%~dp0"
set MARS_HOME=%~dp0
set MARS_VOICE_ENABLED=true
set MARS_LOCAL_MODEL=qwen3.5:4b
rem Speech language. Remove the next line if you speak to MARS in another language.
set MARS_STT_LANGUAGE=en
rem Show your words while you are still speaking.
set MARS_VOICE_LIVE_WORDS=1
rem Build outside this folder, so OneDrive does not copy gigabytes of build files.
set CARGO_TARGET_DIR=%LOCALAPPDATA%\MARS\app-build
set APP=%CARGO_TARGET_DIR%\release\mars-friday.exe
set BUILT=%CARGO_TARGET_DIR%\built-version.txt
rem Start the finished app at once. It is built again only when its Rust code changed.
if not exist "%APP%" goto build
fc /b src-tauri\version.txt "%BUILT%" >nul 2>nul
if errorlevel 1 goto build
"%APP%"
if errorlevel 1 pause
exit /b
:build
where cargo >nul 2>nul
if errorlevel 1 (
  echo Rust is not installed yet. Install it from https://rustup.rs then open a new window.
  pause
  exit /b 1
)
echo The first start builds the app and can take several minutes.
cargo build --release --manifest-path src-tauri\Cargo.toml
if errorlevel 1 (
  pause
  exit /b 1
)
copy /y src-tauri\version.txt "%BUILT%" >nul
"%APP%"
if errorlevel 1 pause
