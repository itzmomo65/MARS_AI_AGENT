# Windows-only PyInstaller recipe. It intentionally collects only pywebview's
# Edge/WebView backend; optional voice, browser, and vision integrations stay
# out of the default desktop executable.
from importlib.util import find_spec

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_dynamic_libs

# pywebview's Windows host dynamically loads both Python.NET's ``clr`` module
# and its WebView2 interop assemblies.  Collect these focused package assets,
# rather than the whole Python environment or optional MARS integrations.
datas = collect_data_files("webview", subdir="lib")
datas += collect_data_files("webview", subdir="js")
datas += collect_data_files("pythonnet")
datas += [("../desktop/frontend/dist", "desktop/frontend/dist")]
binaries = collect_dynamic_libs("webview")
binaries += collect_dynamic_libs("pythonnet")
binaries += collect_dynamic_libs("clr_loader")

# Voice integrations are optional in development.  When the explicit
# ``.[voice]`` extra is present in the build environment, collect only those
# packages and their native assets so the packaged desktop app is self-contained.
# When absent, the normal desktop build stays small and hands-free reports the
# missing local dependency instead of pretending to listen.
hiddenimports = [
    "clr", "clr_loader", "clr_loader.ffi.netfx",
    "webview.guilib", "webview.platforms.win32", "webview.platforms.winforms",
    "webview.platforms.edgechromium",
]
for optional_package in ("sounddevice", "faster_whisper", "pyttsx3"):
    if find_spec(optional_package) is not None:
        package_datas, package_binaries, package_hiddenimports = collect_all(optional_package)
        datas += package_datas
        binaries += package_binaries
        hiddenimports += package_hiddenimports

a = Analysis(
    ["../mars/desktop/launcher.py"],
    pathex=[".."],
    binaries=binaries, datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[], hooksconfig={}, runtime_hooks=[], excludes=[
        "webview.platforms.android", "webview.platforms.cocoa", "webview.platforms.gtk",
        "webview.platforms.qt", "PIL", "numpy", "playwright",
    ], noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.zipfiles, a.datas, [], name="MARS", console=False)
