"""Authoritative local application service used by the desktop API."""

from __future__ import annotations

from dataclasses import asdict, replace
from threading import Lock, Thread
import re
from time import monotonic, perf_counter
from typing import Any

from mars.browser import BrowserLimits, BrowserService, VisibleBrowserProvider
from mars.capabilities import build_capability_manifest, capability_prompt
from mars.config import Settings
from mars.context import ContextAssembler, ContextPolicy, MemoryRetriever
from mars.core.agent import MARSAgent
from mars.core.conversation import ConversationContext, SYSTEM_PROMPT
from mars.filesystem import FilesystemLimits, FilesystemService
from mars.llm.factory import create_llm_provider
from mars.llm.manager import ProviderManager
from mars.memory import SQLiteMemoryStore
from mars.planning import LLMPlanner, PlanValidator
from mars.tasks import SQLiteTaskStore, TaskAgent, TaskManager
from mars.workflows import SQLiteWorkflowStore, WorkflowExecutor
from mars.scheduler import SQLiteSchedulerStore, SchedulerService
from mars.service import BackgroundService
from mars.notifications import NotificationManager
from mars.tasks.manager import TaskLimits
from mars.tools.builtin import create_default_registry
from mars.vision import MockVisionProvider, VisionLimits, VisionPermission, VisionService
from mars.voice import create_speaker_verifier, create_voice_pipeline
from mars.voice.local import WindowsLocalTextToSpeech
from mars.models import Message, Role
from mars.windows import WindowsAgent
from mars.windows.agent import WindowsLimits
from mars.paths import runtime_configuration_path
from mars.intent import DesktopIntentRouter
from mars.history import ChatHistory
from mars.tools.web import register_web_tools
from mars.assistant import Assistant
from mars.workspace import Workspace


class MarsApplication:
    """Keeps the frontend outside MARS Core and denies implicit confirmation."""

    def __init__(self, settings: Settings, agent: MARSAgent, providers: ProviderManager, tasks: TaskManager, workflows: WorkflowExecutor | None = None, scheduler: SchedulerService | None = None, service: BackgroundService | None = None) -> None:
        self.settings = settings
        self.history = ChatHistory(settings.data_dir / "chat_history.jsonl")
        self.agent = agent
        self.assistant = Assistant(self)
        self.workspace = Workspace(self)
        self.providers = providers
        self.tasks = tasks
        self.hands_free_error: str | None = None
        self.hands_free_service: Any | None = None
        self.workflows, self.scheduler, self.service = workflows, scheduler, service
        self._voice_pipeline: Any | None = None
        self._speaker_verifier: Any | None = None
        self._speaker_verifier_error: str | None = None
        self._tts_lock = Lock()
        self._talking = 0
        self._talked_at = 0.0
        self.last_timing: dict[str, float | str] = {}

    def status(self) -> dict[str, Any]:
        return {"llm": self.providers.status(), "configuration": {"runtime_config": str(runtime_configuration_path()), "local_endpoint": self.settings.local_base_url, "timeout": self.settings.llm_timeout}, "voice": self.voice_status(), "tasks": len(self.tasks.list()), "workflows": len(self.workflows.list()) if self.workflows else 0, "schedules": len(self.scheduler.list()) if self.scheduler else 0, "service": self.service.health().as_dict() if self.service else None, "performance": self.last_timing}

    def health(self) -> dict[str, Any]:
        return self.status()

    def list_workflows(self) -> list[dict[str, Any]]:
        return [] if not self.workflows else [{"workflow_id": item.workflow_id, "name": item.definition.name, "status": item.status.value, "error": item.error} for item in self.workflows.list()]

    def list_schedules(self) -> list[dict[str, Any]]:
        return [] if not self.scheduler else self.scheduler.list()

    def notifications(self) -> list[dict[str, object]]:
        return [] if not self.service else self.service.notifications.list()

    def voice_status(self) -> dict[str, Any]:
        # Status must remain responsive. Loading the ECAPA model here blocks
        # the loopback API for tens of seconds in a frozen build. The actual
        # verifier is still created by the hands-free service before accepting
        # a command; status can safely use the persisted profile marker until
        # that verifier has been initialized.
        verifier = self._speaker_verifier
        profile_path = self.settings.speaker_profile_path
        profile_exists = bool(profile_path and profile_path.is_file())
        hands_free_state = getattr(self.hands_free_service, "state", None)
        owner_verified = bool(getattr(self.hands_free_service, "owner_verified", False))
        hands_free_error = getattr(self.hands_free_service, "last_error", None) or self.hands_free_error
        error_stage = getattr(self.hands_free_service, "last_error_stage", None)
        microphone_error = hands_free_error if error_stage in {"MICROPHONE", "MIC_OPEN", "MIC_RECORD"} else None
        stt_error = hands_free_error if error_stage == "STT" else None
        tts_error = hands_free_error if error_stage == "TTS" else None
        return {
            "enabled": self.settings.voice_enabled,
            "microphone": f"error — {microphone_error}" if microphone_error else ("ready" if self.settings.voice_enabled else "disabled"),
            "stt": f"error — {stt_error}" if stt_error else self.settings.stt_provider,
            "tts": f"error — {tts_error}" if tts_error else self.settings.tts_provider,
            "wake_word": self.settings.wake_word,
            "wake_word_active": str(hands_free_state) in {"listening", "ready"},
            "hands_free": self.settings.hands_free_enabled,
            "hands_free_state": str(hands_free_state or ("disabled" if not self.settings.hands_free_enabled else "starting")),
            "owner_voice": "enrolled" if (verifier is not None and verifier.is_enrolled()) or profile_exists else "not_enrolled",
            "owner_profile_path": str(getattr(verifier, "profile_path", profile_path)),
            "owner_profile_exists": profile_exists,
            "wake_report": str(getattr(self.hands_free_service, "wake_report", "")),
            "partial_text": str(getattr(self.hands_free_service, "partial_text", "")),
            "stt_device": str(getattr(getattr(getattr(self.hands_free_service, "pipeline", None), "stt", None), "runtime_device", None) or ""),
            "speaker_verification": "verified" if owner_verified else "ready",
            "hands_free_error": hands_free_error or self._speaker_verifier_error,
            "runtime_error_stage": error_stage,
            "audio_diagnostics": dict(getattr(self._voice_pipeline, "last_audio_diagnostics", {})),
            "last_wake_transcription": str(getattr(self._voice_pipeline, "last_wake_transcription", "")),
        }

    def _get_speaker_verifier(self):
        """Create the owner verifier once; ECAPA model loading is expensive."""
        if self._speaker_verifier is not None or self._speaker_verifier_error:
            return self._speaker_verifier
        try:
            self._speaker_verifier = create_speaker_verifier(
                self.settings.speaker_profile_path,
                threshold=self.settings.speaker_verification_threshold,
                model=self.settings.speaker_model,
            )  # type: ignore[arg-type]
        except (RuntimeError, ValueError) as error:
            self._speaker_verifier_error = str(error)
        return self._speaker_verifier

    def set_voice(self, pipeline) -> None:
        """MARS and FRIDAY each speak in their own voice."""
        if hasattr(pipeline.tts, "who"):
            pipeline.tts.who = self.assistant.persona

    def _pipeline(self):
        if self._voice_pipeline is None:
            self._voice_pipeline = create_voice_pipeline(self.settings, lambda text: self.chat(text, speak=False)["message"])
            self.set_voice(self._voice_pipeline)
            self._voice_pipeline.enable()
        return self._voice_pipeline

    def chat(self, message: str, *, speak: bool = True, source: str = "typed") -> dict[str, str]:
        if not isinstance(message, str) or not message.strip() or len(message) > 8_000:
            raise ValueError("Chat message must be between 1 and 8000 characters")
        started = perf_counter()
        # Saved before thinking starts, so spoken words appear on screen at once.
        self.history.add("user", message, source)
        try:
            result = self._answer(message, started, source)
        except Exception as error:
            self.history.add("mars", f"Error: {error}", source)
            raise
        self.history.add("mars", result["message"] or "(The model returned an empty reply.)", source)
        if speak and self.settings.voice_enabled:
            tts_started = perf_counter()
            tts = self._pipeline().tts
            # All local TTS backends run on one serialized worker. This keeps
            # Piper and SAPI from blocking the HTTP/UI request and prevents
            # overlapping utterances when messages arrive quickly.
            Thread(target=self._speak_desktop_response, args=(tts, result["message"], tts_started), daemon=True, name="mars-tts").start()
            self.last_timing["tts_dispatch_seconds"] = round(perf_counter() - tts_started, 3)
        return result

    def stop_talking(self) -> None:
        pipelines = (self._voice_pipeline, getattr(self.hands_free_service, "pipeline", None))
        for pipeline in pipelines:
            stop = getattr(getattr(pipeline, "tts", None), "stop", None)
            if callable(stop):
                stop()

    def announce(self, text: str) -> None:
        """Show and speak something MARS says on its own, such as a reminder."""
        self.history.add("mars", text, "reminder")
        if self.settings.voice_enabled:
            tts = self._pipeline().tts
            Thread(target=self._speak_desktop_response, args=(tts, text, perf_counter()), daemon=True, name="mars-tts-reminder").start()

    def _answer(self, message: str, started: float, source: str = "typed") -> dict[str, str]:
        if source == "voice" and self.workspace.active():
            reply = self.workspace.handle(message, source)
            self.last_timing = {"route": "friday", "response_seconds": round(perf_counter() - started, 3)}
            return {"message": reply, "provider": "friday", "model": "workspace"}
        if called := re.match(r"\s*(?:(?:hey|ok|okay)[, ]+)?friday\b[,.!: ]+(.+)", message, re.I | re.S):
            reply = self.workspace.ask_friday(called[1].strip(), source)
            self.last_timing = {"route": "friday", "response_seconds": round(perf_counter() - started, 3)}
            return {"message": reply, "provider": "friday", "model": "workspace"}
        reply = self.assistant.handle(message, source)
        if reply is not None:
            self.last_timing = {"route": "assistant", "response_seconds": round(perf_counter() - started, 3)}
            return {"message": reply, "provider": "mars_assistant", "model": "command"}
        routed = DesktopIntentRouter(self.agent).route(message)
        if routed is None:
            llm_started = perf_counter()
            tool_markers = ("open ", "launch ", "start ", "search ", "browse", "file", "folder", "remember", "forget", "task", "schedule", "calculate", "latest", "current", "today", "time")
            response = self.agent.chat_with_tools(message) if any(marker in message.casefold() for marker in tool_markers) else self.agent.chat(message, include_tools=False)
            said = response.message.content
            if "<tool_call>" in said or "<function=" in said:  # The model wrote a command as text; nothing ran.
                said = "I didn't do that. Please say it another way, for example 'take a screenshot'."
            result = {"message": said, "provider": response.provider, "model": response.model}
            self.last_timing = {"route": "llm", "llm_seconds": round(perf_counter() - llm_started, 3), "response_seconds": round(perf_counter() - started, 3)}
        else:
            result = {"message": routed.message, "provider": "mars_router", "model": "deterministic"}
            self.last_timing = {"route": routed.tool, "response_seconds": round(routed.elapsed_seconds, 3)}
        return result

    def chat_stream(self, message: str):
        """Yield local no-tool LLM chunks and persist the final assistant turn."""
        if not isinstance(message, str) or not message.strip() or len(message) > 8_000:
            raise ValueError("Chat message must be between 1 and 8000 characters")
        # Commands and tool requests take the same path as normal chat.
        tool_markers = ("open ", "launch ", "start ", "search ", "browse", "file", "folder", "remember", "forget", "task", "schedule", "calculate", "latest", "current", "today", "time")
        if self.assistant.parse(message) or DesktopIntentRouter(self.agent).route_matches(message) or any(marker in message.casefold() for marker in tool_markers):
            yield self.chat(message, speak=False)["message"]
            return
        provider = self.agent.provider
        stream = getattr(provider, "generate_stream", None)
        if not callable(stream):
            raise RuntimeError("Streaming is unavailable for the active provider")
        request = self.agent.conversation.request(message, available_tools=())
        if self.agent.context_assembler is not None:
            context_text = self.agent.context_assembler.as_text(self.agent.context_assembler.assemble(message))
            if context_text:
                request = replace(request, system_prompt=request.system_prompt + "\nRELEVANT PERSISTENT CONTEXT (use only when relevant):\n" + context_text)
        self.history.add("user", message, "typed")
        chunks = []
        for chunk in stream(request):
            chunks.append(chunk)
            yield chunk
        self.history.add("mars", "".join(chunks), "typed")
        self.agent.conversation.add_response(Message(Role.ASSISTANT, "".join(chunks)))

    def speak_stream_sentence(self, sentence: str) -> None:
        """Queue one completed streamed sentence on the normal TTS worker."""
        if self.settings.voice_enabled and sentence.strip():
            tts = self._pipeline().tts
            Thread(target=self._speak_desktop_response, args=(tts, sentence.strip(), perf_counter()), daemon=True, name="mars-tts-stream").start()

    def _speak_desktop_response(self, tts: Any, message: str, started: float) -> None:
        self._talking += 1
        try:
            with self._tts_lock:
                tts.speak(message)
            self.last_timing["tts_seconds"] = round(perf_counter() - started, 3)
        except Exception as error:
            # The text response remains valid; surface a safe stage-specific
            # error through status without turning a completed chat into a
            # failed HTTP request.
            self.hands_free_error = f"Text-to-speech playback failed: {str(error).replace(chr(10), ' ')[:240]}"
        finally:
            self._talking -= 1
            self._talked_at = monotonic()

    def talked_since(self, began: float) -> bool:
        """Whether the microphone may have heard the app's own voice."""
        return self._talking > 0 or self._talked_at > began

    def create_task(self, request: str) -> dict[str, Any]:
        planner = LLMPlanner(self.agent.provider, self.agent.registry, PlanValidator(self.agent.registry))
        task = TaskAgent(planner, self.tasks).create_from_request(request)
        # Safe steps may run immediately; confirmation-gated steps stop at the
        # backend-owned waiting state and are never approved by the frontend.
        self.tasks.start(task.task_id)
        return self.task_summary(self.tasks.get(task.task_id))

    def cancel_task(self, task_id: str) -> dict[str, Any]:
        return self.task_summary(self.tasks.cancel(task_id))

    def confirm_task(self, task_id: str, approved: bool) -> dict[str, Any]:
        if not isinstance(approved, bool):
            raise ValueError("Confirmation decision must be a boolean")
        result = self.tasks.resume(task_id, lambda _name, _details: approved)
        return {"task_id": result.task_id, "status": result.status.value, "error": result.error}

    def list_tasks(self) -> list[dict[str, Any]]:
        return [self.task_summary(task) for task in self.tasks.list()]

    @staticmethod
    def task_summary(task: Any) -> dict[str, Any]:
        return {
            "task_id": task.task_id, "description": task.description,
            "status": task.status.value, "current_step": task.current_step,
            "total_steps": task.total_steps, "error": task.error,
            "confirmation": task.pending_confirmation,
        }

    def connect_openai(self) -> dict[str, str]:
        self.providers.connect_openai()
        return self.providers.status()

    def disconnect_openai(self) -> dict[str, str]:
        self.providers.disconnect_openai()
        return self.providers.status()

    def voice_test(self) -> dict[str, str]:
        pipeline = self._pipeline()
        response = pipeline.push_to_talk()
        return {"message": response, "transcription": pipeline.last_transcription or ""}


def create_application(settings: Settings | None = None) -> MarsApplication:
    settings = settings or Settings.from_environment()
    providers = ProviderManager(settings)
    provider = providers if settings.llm_provider == "local" else create_llm_provider(settings)
    filesystem = FilesystemService(settings.allowed_roots, FilesystemLimits(settings.max_file_read_size, settings.max_file_write_size, settings.max_directory_entries))
    windows = WindowsAgent(limits=WindowsLimits(max_processes=settings.max_directory_entries, max_windows=settings.max_directory_entries, clipboard_enabled=settings.windows_clipboard_enabled))
    vision = VisionService(MockVisionProvider(), permission=VisionPermission.ALLOWED if settings.vision_enabled else VisionPermission.DISABLED, limits=VisionLimits(settings.max_image_bytes, settings.max_image_width, settings.max_image_height, max_requests=settings.vision_max_requests, max_response_characters=settings.vision_max_response_characters, max_operation_seconds=settings.vision_timeout_seconds))
    browser = BrowserService(VisibleBrowserProvider(), BrowserLimits(settings.max_browser_navigation, settings.max_browser_clicks, settings.max_browser_text_entries, max_extracted_text=settings.max_browser_extracted_text, max_operation_seconds=settings.browser_operation_timeout_seconds))
    memory = SQLiteMemoryStore(settings.data_dir / "mars.db")
    capabilities = (
        " Runtime capability facts are generated from the live registry and settings. "
        f"local text-to-speech is {'available' if settings.tts_provider == 'local' else 'unavailable'}. "
        "Do not describe MARS as text-only when local TTS is available. "
        "Never say you opened, played or changed anything unless a tool result in this turn shows it. "
        "MARS has built-in commands the owner can say one at a time: open an app, play something on YouTube, "
        "volume up or down, keyboard shortcuts, mouse moving and clicking, take a screenshot, lock my screen, remind me, find or read a file, search for something."
    )
    registry = create_default_registry(
        filesystem_service=filesystem,
        windows_agent=windows,
        allowed_applications=settings.allowed_applications | frozenset({"calculator"}),
        vision_service=vision,
        browser_service=browser,
    )
    register_web_tools(registry)
    manifest = build_capability_manifest(settings, registry, providers)
    agent = MARSAgent(provider, registry, allowed_permissions=settings.allowed_permissions, memory_store=memory, conversation=ConversationContext(SYSTEM_PROMPT + capabilities + capability_prompt(manifest), max_messages=8), context_assembler=ContextAssembler(MemoryRetriever(memory), ContextPolicy(settings.max_context_memories, settings.max_context_characters)))
    tasks = TaskManager(agent, PlanValidator(agent.registry), TaskLimits(settings.task_max_steps, settings.task_max_tool_calls, settings.task_max_retries, settings.task_max_confirmations, settings.task_max_output_size, settings.task_max_execution_seconds, settings.retry_backoff_seconds), SQLiteTaskStore(settings.data_dir / "tasks.db"))
    workflows = WorkflowExecutor(tasks, SQLiteWorkflowStore(settings.data_dir / "tasks.db"))
    scheduler = SchedulerService(SQLiteSchedulerStore(settings.data_dir / "tasks.db"), workflows, max_jobs=settings.max_scheduled_jobs, max_executions_per_run=settings.max_scheduled_executions_per_interval)
    service = BackgroundService(scheduler, NotificationManager(history_limit=settings.notification_history_limit), poll_interval_seconds=settings.service_poll_interval_seconds)
    return MarsApplication(settings, agent, providers, tasks, workflows, scheduler, service)
