# Windows-only PyInstaller recipe. It intentionally collects only pywebview's
# Edge/WebView backend; optional voice, browser, and vision integrations stay
# out of the default desktop executable.
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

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

a = Analysis(
    ["../mars/desktop/launcher.py"],
    pathex=[".."],
    binaries=binaries, datas=datas,
    hiddenimports=[
        "clr", "clr_loader", "clr_loader.ffi.netfx",
        "webview.guilib", "webview.platforms.win32", "webview.platforms.winforms",
        "webview.platforms.edgechromium",
    ],
    hookspath=[], hooksconfig={}, runtime_hooks=[], excludes=[
        "webview.platforms.android", "webview.platforms.cocoa", "webview.platforms.gtk",
        "webview.platforms.qt", "PIL", "numpy", "playwright",
        "sounddevice", "faster_whisper", "pyttsx3",
    ], noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.zipfiles, a.datas, [], name="MARS", console=False)
