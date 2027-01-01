"""Optional visible native shell for the loopback-only MARS desktop UI."""

from threading import Thread
from threading import Event
import argparse
import logging
from logging.handlers import RotatingFileHandler
from dataclasses import replace
import json
from urllib.request import urlopen
import webbrowser
import os
import sys
from time import sleep

from mars.desktop.application import create_application
from mars.desktop.server import create_server
from mars.desktop import tray
from mars.workspace.desktop import default_home
from mars.assistant import window
from mars.voice import HandsFreeVoiceService, VoicePipelineError, create_speaker_verifier, create_voice_pipeline
from mars.voice.local import FasterWhisperSpeechToText, SoundDeviceMicrophone, WindowsLocalTextToSpeech
from mars.paths import application_data_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Launch the local MARS desktop shell")
    parser.add_argument("--smoke-test", action="store_true", help="Verify the bundled loopback API and UI assets without opening a window")
    parser.add_argument("--voice-smoke-test", action="store_true", help="Verify bundled local voice readiness without recording or speaking")
    parser.add_argument("--hands-free", action="store_true", help="Start the enrolled, local ARISE listener after opening MARS")
    parser.add_argument("--background", action="store_true", help="Run the enrolled ARISE listener without opening a window")
    parser.add_argument(
        "--speak-demo",
        nargs="?",
        const="Hello. I am MARS. This is a real Windows voice test.",
        metavar="TEXT",
        help="Speak one explicit local TTS test phrase (or the Windows TTS diagnostic phrase), then exit",
    )
    parser.add_argument("--tts-diagnostic", action="store_true", help="Write safe packaged Windows TTS diagnostics, then exit")
    parser.add_argument("--tray", action="store_true", help="Run from the notification area without a window")
    parser.add_argument("--shell", action="store_true", help="Run behind the MARS app window (src-tauri)")
    args = parser.parse_args(argv)
    _log_to_file()
    background_mutex = None
    if args.background:
        background_mutex = _acquire_background_mutex()
        if background_mutex is None:
            print("MARS background listener is already running", flush=True)
            return 0
    application = create_application()
    server = create_server(application, port=0)
    thread = Thread(target=server.serve_forever, name="mars-loopback-api", daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    application.workspace.url = url
    if not (args.smoke_test or args.voice_smoke_test or args.speak_demo is not None or args.tts_diagnostic):
        try:
            application.workspace.use_home(default_home())
        except (OSError, RuntimeError) as error:
            logging.getLogger(__name__).warning("FRIDAY desktop folder is unavailable: %s", error)
    try:
        if args.smoke_test:
            # Frozen voice builds may spend several seconds initializing the
            # local STT/owner-verification stack before the first status call.
            with urlopen(f"{url}api/status", timeout=120) as response:
                if response.status != 200:
                    raise RuntimeError("MARS API smoke test failed")
            with urlopen(url, timeout=120) as response:
                body = response.read()
                if response.status != 200 or len(body) < 100:
                    raise RuntimeError("MARS desktop asset smoke test failed")
            print("MARS desktop smoke test passed")
            return 0
        if args.voice_smoke_test:
            # This verifies the *frozen executable's* optional voice imports
            # and native backends without capturing microphone audio, speaking,
            # uploading data, or invoking an LLM.
            microphone = SoundDeviceMicrophone(
                max_duration=application.settings.max_voice_recording_seconds,
                max_audio_bytes=application.settings.max_voice_audio_bytes,
                device=application.settings.voice_microphone_device,
            )
            microphone.start(); microphone.stop()
            stt = FasterWhisperSpeechToText(
                application.settings.stt_model,
                max_audio_bytes=application.settings.max_voice_audio_bytes,
                language=application.settings.voice_language,
                allow_model_download=application.settings.stt_allow_model_download,
            )
            stt._get_model()
            # Validate the configured TTS backend rather than assuming the
            # legacy SAPI provider. Neural Piper is a supported local option.
            tts_pipeline = create_voice_pipeline(application.settings, lambda text: text)
            tts = tts_pipeline.tts
            if hasattr(tts, "_get_voice"):
                tts._get_voice()
            elif isinstance(tts, WindowsLocalTextToSpeech):
                tts._get_engine()
            else:
                raise RuntimeError("Configured TTS provider is unavailable")
            verifier = create_speaker_verifier(
                application.settings.speaker_profile_path,
                threshold=application.settings.speaker_verification_threshold,
                model=application.settings.speaker_model,
            )
            if not verifier.is_enrolled():
                raise RuntimeError("Packaged owner voice profile is not enrolled")
            print("MARS packaged voice smoke test passed")
            return 0
        if args.speak_demo is not None:
            pipeline = create_voice_pipeline(application.settings, lambda text: application.chat(text)["message"])
            pipeline.enable()
            tts = pipeline.tts
            report = tts.diagnostic() if isinstance(tts, WindowsLocalTextToSpeech) else {"provider": type(tts).__name__}
            report["say_invoked"] = True
            pipeline.speak_test(args.speak_demo)
            report["playback_completed"] = True
            _write_tts_diagnostic(report)
            print("MARS packaged TTS demonstration passed")
            return 0
        if args.tts_diagnostic:
            tts = WindowsLocalTextToSpeech(application.settings.tts_voice)
            _write_tts_diagnostic(tts.diagnostic())
            print("MARS packaged TTS diagnostic passed")
            return 0
        application.assistant.reminders.start(application.announce)
        window.watch()
        voice: list = []

        def start_voice() -> None:
            if args.hands_free or application.settings.hands_free_enabled:
                settings = replace(application.settings, hands_free_enabled=True, voice_enabled=True)
                application.settings = settings
                try:
                    pipeline = create_voice_pipeline(settings, lambda text: application.chat(text, speak=False, source="voice")["message"])
                    application.set_voice(pipeline)
                    verifier = create_speaker_verifier(settings.speaker_profile_path, threshold=settings.speaker_verification_threshold, model=settings.speaker_model)  # type: ignore[arg-type]
                    hands_free = HandsFreeVoiceService(pipeline, verifier, enabled=True, listen_seconds=settings.hands_free_listen_seconds)
                    hands_free.workspace = application.workspace
                    hands_free.talked_since = application.talked_since
                    hands_free.start()
                    application.hands_free_service = hands_free
                    voice.append(hands_free)
                except (ValueError, RuntimeError, VoicePipelineError) as error:
                    # Startup remains visible and removable even on a machine that
                    # has not installed the explicitly optional local voice stack.
                    application.hands_free_error = str(error)

        if args.shell:
            # The window appears at once; the voice models load behind it.
            Thread(target=start_voice, name="mars-voice-start", daemon=True).start()
        else:
            start_voice()
        if args.shell:
            _serve_shell(application, url)
            return 0
        if args.tray:
            shutdown_event = Event()
            application.background_shutdown_event = shutdown_event
            tray.run(url, application.stop_talking, shutdown_event)
            return 0
        if args.background:
            # Login-started mode intentionally has no visible window, but the
            # loopback API and enrolled hands-free listener remain alive. A
            # local POST /api/shutdown is the explicit, user-controlled exit.
            shutdown_event = Event()
            application.background_shutdown_event = shutdown_event
            shutdown_event.wait()
            return 0
        try:
            # pywebview's Windows host dynamically imports ``clr``. Import it
            # here as well so frozen builds include pythonnet's extension and
            # its packaging hooks collect the required runtime assets.
            import clr  # type: ignore[import-not-found]
            import webview  # optional: Windows WebView host, never loaded for CLI/API use
        except ImportError:
            webbrowser.open(url)
            input("MARS is open in your browser. Press Enter to stop it. ")
        else:
            webview.create_window("MARS", url, width=1200, height=800, min_size=(900, 600))
            application.workspace.window = _workspace_window(webview, application.workspace)
            webview.start()
    finally:
        for service in locals().get('voice', []):
            service.stop()
        server.shutdown(); server.server_close()
        _release_background_mutex(background_mutex)
    return 0


def _serve_shell(application, url: str, lines=None) -> None:
    """Tell the app window which pages to show, until it closes our input."""
    application.workspace.window = lambda page: print(f"MARS_OPEN={page}", flush=True)
    application.workspace.window_close = lambda: print("MARS_CLOSE=friday", flush=True)
    application.workspace.native_browser = lambda order: print(f"MARS_BROWSER={json.dumps(order)}", flush=True)
    print(f"MARS_URL={url}", flush=True)
    for line in (lines if lines is not None else _shell_input()):
        if line.strip() == "closed friday":
            application.workspace.close()
        elif line.startswith("web "):
            application.workspace.web_answer(line[4:].strip())
        elif line.startswith("browsed "):
            application.workspace.browsed = line[8:].strip()  # "tab address"


def _shell_input():
    """Lines from the app window, until it closes the pipe.

    On Windows a thread that waits inside a read of standard input can freeze
    other threads that load libraries or start programs (the voice models do).
    So look whether something has arrived, and only then read it.
    """
    if os.name != "nt":
        yield from sys.stdin
        return
    import ctypes
    import msvcrt
    from ctypes import wintypes

    peek = ctypes.WinDLL("kernel32", use_last_error=True).PeekNamedPipe
    peek.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
    peek.restype = wintypes.BOOL
    number = sys.stdin.fileno()
    yield from _pipe_lines(number, lambda: _waiting(peek, msvcrt.get_osfhandle(number), wintypes.DWORD(), ctypes.byref))


def _waiting(peek, handle, count, reference) -> int | None:
    """How many bytes are ready, or None once the other end has closed."""
    return count.value if peek(handle, None, 0, None, reference(count), None) else None


def _pipe_lines(number: int, waiting, pause: float = 0.2):
    held = b""
    while (ready := waiting()) is not None:
        if not ready:
            sleep(pause)
            continue
        chunk = os.read(number, ready)
        if not chunk:
            return
        *whole, held = (held + chunk).split(b"\n")
        for line in whole:
            yield line.decode("utf-8", errors="replace")


def _workspace_window(webview, workspace):
    """Open FRIDAY in a second window of the desktop app, or bring it forward."""
    opened: list = []

    def closed() -> None:
        opened.clear()
        workspace.close()  # No window, so no listening without the wake word.

    def shut() -> None:
        if opened:
            opened[0].destroy()

    workspace.window_close = shut

    def show(url: str) -> None:
        desk = url.endswith("/desktop")
        if opened:
            if desk:
                opened[0].load_url(url)
            opened[0].restore()
            opened[0].show()
            return
        window = webview.create_window("FRIDAY workspace", url, width=1400, height=860, min_size=(1000, 650), text_select=True, fullscreen=desk)
        window.events.closed += closed
        opened.append(window)

    return show


def _log_to_file() -> None:
    """Keep a small error log, so problems can be traced after the window closes."""
    try:
        path = application_data_dir() / "mars.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=500_000, backupCount=1, encoding="utf-8")
    except OSError:
        return
    handler.setLevel(logging.INFO)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)


def _acquire_background_mutex():
    """Allow only one login/background listener to own the microphone."""
    lock_path = application_data_dir().parent / "background-listener.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        handle = lock_path.open("x", encoding="ascii")
        handle.write(str(os.getpid()))
        handle.flush()
        return (lock_path, handle)
    except FileExistsError:
        return None


def _release_background_mutex(lock) -> None:
    if not lock:
        return
    path, handle = lock
    handle.close()
    try:
        path.unlink()
    except OSError:
        pass


def _write_tts_diagnostic(report: dict) -> None:
    """Persist bounded non-secret TTS diagnostics for a console-less EXE."""
    path = application_data_dir().parent / "tts-diagnostic.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
