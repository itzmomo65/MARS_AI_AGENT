# Windows-only PyInstaller recipe. It intentionally collects only pywebview's
# Edge/WebView backend; optional voice, browser, and vision integrations stay
# out of the default desktop executable.
from PyInstaller.utils.hooks import collect_data_files

datas = collect_data_files("webview", includes=["*.html", "*.js", "*.css"])
datas += [("../desktop/frontend/dist", "desktop/frontend/dist")]

a = Analysis(
    ["../mars/desktop/launcher.py"],
    pathex=[".."],
    binaries=[], datas=datas,
    hiddenimports=["webview.platforms.edgechromium", "webview.guilib", "clr_loader", "pythonnet"],
    hookspath=[], hooksconfig={}, runtime_hooks=[], excludes=[
        "webview.platforms.android", "webview.platforms.cocoa", "webview.platforms.gtk",
        "webview.platforms.qt", "webview.platforms.winforms", "PIL", "numpy", "playwright",
        "sounddevice", "faster_whisper", "pyttsx3",
    ], noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.zipfiles, a.datas, [], name="MARS", console=False)
