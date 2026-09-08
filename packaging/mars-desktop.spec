# Windows-only PyInstaller recipe. It intentionally collects only pywebview's
# Edge/WebView backend; optional voice, browser, and vision integrations stay
# out of the default desktop executable.
from importlib.util import find_spec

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
# faster-whisper imports its decoder, tokenizer, VAD, CTranslate2 and PyAV
# layers dynamically.  Explicitly include only the modules exercised by MARS,
# plus their data/DLLs; collect_all() would sweep in unrelated optional
# scientific packages from the build environment.
voice_runtime = (
    "sounddevice", "faster_whisper", "ctranslate2", "av", "onnxruntime",
    "tokenizers", "pyttsx3", "comtypes", "win32com", "speechbrain", "torch", "torchaudio",
)
if all(find_spec(package) is not None for package in voice_runtime):
    hiddenimports += [
        "sounddevice", "faster_whisper", "faster_whisper.audio",
        "faster_whisper.feature_extractor", "faster_whisper.tokenizer",
        "faster_whisper.transcribe", "faster_whisper.utils", "faster_whisper.vad",
        "ctranslate2", "av", "onnxruntime", "tokenizers", "numpy",
        "pyttsx3", "pyttsx3.drivers.sapi5", "comtypes", "win32com.client", "pythonnet", "clr",
        "speechbrain", "speechbrain.inference.speaker", "torch", "torchaudio",
    ]
    for package in ("faster_whisper", "ctranslate2", "av", "onnxruntime", "tokenizers", "numpy", "pyttsx3", "comtypes", "win32com", "speechbrain", "torch", "torchaudio"):
        datas += collect_data_files(package)
        binaries += collect_dynamic_libs(package)

a = Analysis(
    ["../mars/desktop/launcher.py"],
    pathex=[".."],
    binaries=binaries, datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[], hooksconfig={}, runtime_hooks=[], excludes=[
        "webview.platforms.android", "webview.platforms.cocoa", "webview.platforms.gtk",
        "webview.platforms.qt", "PIL", "playwright",
        # PyAV exposes optional analysis/ML integration points. MARS only uses
        # it to decode audio for faster-whisper, so do not bundle these unused
        # heavyweight packages if they happen to be present in the build env.
        "pandas", "scipy", "torch", "matplotlib", "IPython",
    ], noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.zipfiles, a.datas, [], name="MARS", console=False)
