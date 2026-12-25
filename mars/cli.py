"""Command-line entry point for MARS Foundation."""

import argparse
import json
import shlex
import sys
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen
from dataclasses import asdict

from mars.config import Settings
from mars.browser import BrowserLimits, BrowserService, MockBrowserProvider
from mars.context import ContextAssembler, ContextPolicy, MemoryRetriever
from mars.core.agent import MARSAgent
from mars.filesystem import FilesystemLimits, FilesystemService
from mars.llm.factory import create_llm_provider
from mars.llm.manager import ProviderManager
from mars.llm.provider import LLMProviderError
from mars.logging_config import configure_logging
from mars.memory import Importance, MemoryCategory, SQLiteMemoryStore
from mars.tools.builtin import create_default_registry
from mars.planning import Plan, PlanStep, PlanValidator
from mars.tasks import SQLiteTaskStore, TaskManager
from mars.tasks.manager import TaskLimits
from mars.workflows import SQLiteWorkflowStore, WorkflowDefinition, WorkflowExecutor
from mars.scheduler import SQLiteSchedulerStore, SchedulerService
from mars.service import BackgroundService
from mars.notifications import NotificationManager
from datetime import datetime, timezone
from mars.voice import VoicePipelineError, create_speaker_verifier, create_voice_pipeline
from mars.voice.local import FasterWhisperSpeechToText, SoundDeviceMicrophone, WindowsLocalTextToSpeech
from mars.voice.cli import voice_status
from mars.voice.startup import disable_startup, enable_startup, startup_launcher_path
from mars.vision import MockVisionProvider, VisionLimits, VisionPermission, VisionService
from mars.windows import WindowsAgent
from mars.windows.agent import WindowsLimits
from mars.upgrades import UpgradeError, UpgradeManager


def confirm_tool_call(call: object, details: dict[str, object]) -> bool:
    print(json.dumps({"confirmation_required": details}, indent=2, default=str))
    return input("Confirm this model-requested operation? [y/N] ").strip().lower() in {"y", "yes"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="MARS local AI foundation")
    parser.add_argument("--message", help="Send one message and exit")
    parser.add_argument("--category", choices=[category.value for category in MemoryCategory])
    parser.add_argument("--content", help="Memory content")
    parser.add_argument("--source", default="user")
    parser.add_argument("--importance", choices=[importance.value for importance in Importance])
    parser.add_argument("--tag", action="append", default=[])
    parser.add_argument("--project", help="Project identifier for project-scoped memory")
    parser.add_argument("--destination")
    parser.add_argument("--new-name")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--encoding", default="utf-8")
    parser.add_argument("command", nargs="*", help="Optional tool command")
    return parser


def run_tool_command(agent: MARSAgent, parts: list[str]) -> int:
    if not parts or parts[0] != "tool":
        print("Error: command must start with 'tool'")
        return 2
    if len(parts) == 2 and parts[1] == "list":
        print(json.dumps(agent.registry.discover(), indent=2))
        return 0
    if len(parts) < 2:
        print("Error: missing tool name")
        return 2

    name = parts[1].replace("-", "_")
    if name == "calculate":
        name = "calculator"
    if name == "echo":
        arguments = {"message": " ".join(parts[2:])}
    elif name == "calculator":
        arguments = {"expression": " ".join(parts[2:])}
    elif name in {"time", "system_info"}:
        arguments = {}
    else:
        arguments = {}

    result = agent.execute_tool(name, arguments)
    print(json.dumps(result.as_dict(), indent=2, default=str))
    return 0 if result.success else 2


def run_upgrade_command(parts: list[str]) -> int:
    """Manage approval-gated code proposals in an isolated worktree."""
    manager = UpgradeManager()
    if len(parts) == 1 or parts[1] == "list":
        print(json.dumps([asdict(item) for item in manager.list()], indent=2))
        return 0
    operation = parts[1]
    try:
        if operation == "propose" and len(parts) >= 4:
            description = parts[2]
            patch_path = Path(parts[3]).resolve()
            proposal = manager.propose(description, patch_path.read_text(encoding="utf-8"))
            print(json.dumps(asdict(proposal), indent=2))
            return 0
        if operation == "show" and len(parts) == 3:
            print(manager.inspect(parts[2]))
            return 0
        if operation == "approve" and len(parts) == 3:
            proposal = manager.apply(parts[2])
            print(json.dumps(asdict(proposal), indent=2))
            return 0
        if operation in {"cleanup", "rollback"} and len(parts) == 3:
            proposal = manager.cleanup(parts[2])
            print(json.dumps(asdict(proposal), indent=2))
            return 0
    except (OSError, UpgradeError) as error:
        print(f"Error: {error}")
        return 2
    print("Usage: upgrade list | propose <description> <patch-file> | show <id> | approve <id> | cleanup <id>")
    return 2


def run_task_command(agent: MARSAgent, parts: list[str], settings: Settings) -> int:
    if len(parts) < 2:
        print("Error: missing task operation")
        return 2
    manager = TaskManager(
        agent,
        PlanValidator(agent.registry),
        TaskLimits(
            max_steps=settings.task_max_steps,
            max_tool_calls=settings.task_max_tool_calls,
            max_retries=settings.task_max_retries,
            max_confirmations=settings.task_max_confirmations,
            max_output_size=settings.task_max_output_size,
            max_execution_seconds=settings.task_max_execution_seconds,
        ),
        SQLiteTaskStore(settings.data_dir / "tasks.db"),
    )
    if parts[1] == "list":
        print(json.dumps([_task_summary(task) for task in manager.list()], indent=2))
        return 0
    if parts[1] == "status":
        if len(parts) < 3:
            print("Error: task status requires an ID")
            return 2
        try:
            print(json.dumps(_task_summary(manager.get(parts[2])), indent=2))
            return 0
        except KeyError as error:
            print(json.dumps({"error": str(error)}))
            return 2
    if parts[1] == "demo":
        task = manager.create(
            "Deterministic MARS task demo",
            Plan((
                PlanStep("one", "echo", {"message": "task started"}),
                PlanStep("two", "calculator", {"expression": "2 + 2"}, depends_on=("one",)),
            )),
        )
        result = manager.start(task.task_id)
        print(json.dumps({"task_id": result.task_id, "status": result.status.value, "steps": len(result.step_results)}, indent=2))
        return 0
    print(f"Error: unknown task operation: {parts[1]}")
    return 2


def _workflow_executor(agent: MARSAgent, settings: Settings) -> WorkflowExecutor:
    tasks = TaskManager(agent, PlanValidator(agent.registry), TaskLimits(settings.task_max_steps, settings.task_max_tool_calls, settings.task_max_retries, settings.task_max_confirmations, settings.task_max_output_size, settings.task_max_execution_seconds), SQLiteTaskStore(settings.data_dir / "tasks.db"))
    return WorkflowExecutor(tasks, SQLiteWorkflowStore(settings.data_dir / "tasks.db"))


def _background_service(agent: MARSAgent, settings: Settings) -> BackgroundService:
    scheduler = SchedulerService(SQLiteSchedulerStore(settings.data_dir / "tasks.db"), _workflow_executor(agent, settings), max_jobs=settings.max_scheduled_jobs, max_executions_per_run=settings.max_scheduled_executions_per_interval)
    return BackgroundService(scheduler, NotificationManager(history_limit=settings.notification_history_limit), poll_interval_seconds=settings.service_poll_interval_seconds)


def run_service_command(agent: MARSAgent, parts: list[str], settings: Settings) -> int:
    service = _background_service(agent, settings)
    operation = parts[1] if len(parts) > 1 else "status"
    if operation == "status":
        print(json.dumps(service.health().as_dict(), indent=2)); return 0
    if operation == "health":
        print(json.dumps(service.health().as_dict(), indent=2)); return 0
    if operation == "tick":
        service.start(); print(json.dumps({"jobs": service.tick(), "health": service.health().as_dict()}, indent=2)); service.stop(); return 0
    if operation == "start":
        print("MARS service running in this foreground terminal; press Ctrl+C to stop.")
        service.run_forever(); return 0
    if operation == "stop":
        # A separately launched process is never killed by a loose PID or shell command.
        service.stop(); print("No persistent OS service is installed. Stop the foreground service with Ctrl+C."); return 0
    print("Error: service operation must be status, health, tick, start, or stop"); return 2


def run_workflow_command(agent: MARSAgent, parts: list[str], settings: Settings) -> int:
    executor = _workflow_executor(agent, settings)
    operation = parts[1] if len(parts) > 1 else "list"
    if operation == "list": print(json.dumps([{"workflow_id": item.workflow_id, "name": item.definition.name, "status": item.status.value} for item in executor.list()], indent=2)); return 0
    if operation == "status" and len(parts) > 2:
        run=executor.get(parts[2]); print(json.dumps({"workflow_id":run.workflow_id,"status":run.status.value,"checkpoints":run.checkpoints,"error":run.error}, indent=2)); return 0
    if operation == "demo":
        run=executor.create(WorkflowDefinition("Deterministic workflow demo", "Safe mock workflow", Plan((PlanStep("one", "echo", {"message":"workflow started"}), PlanStep("two", "calculator", {"expression":"2 + 3"}, depends_on=("one",)))))); run=executor.start(run.workflow_id); print(json.dumps({"workflow_id":run.workflow_id,"status":run.status.value},indent=2)); return 0
    print("Error: workflow operation must be list, status, or demo"); return 2


def run_schedule_command(agent: MARSAgent, parts: list[str], settings: Settings) -> int:
    scheduler=SchedulerService(SQLiteSchedulerStore(settings.data_dir / "tasks.db"), _workflow_executor(agent, settings), max_jobs=settings.max_scheduled_jobs, max_executions_per_run=settings.max_scheduled_executions_per_interval)
    operation=parts[1] if len(parts)>1 else "list"
    if operation == "list": print(json.dumps(scheduler.list(), indent=2)); return 0
    if operation == "run-due": print(json.dumps(scheduler.run_due(), indent=2)); return 0
    if operation == "demo":
        job=scheduler.schedule_reminder("Deterministic scheduler demo", datetime.now(timezone.utc)); print(json.dumps(scheduler.run_due(), indent=2)); return 0
    if operation == "cancel" and len(parts)>2: print(json.dumps(scheduler.cancel(parts[2]),indent=2)); return 0
    print("Error: schedule operation must be list, run-due, demo, or cancel"); return 2


def _task_summary(task: object) -> dict[str, object]:
    return {
        "task_id": task.task_id,
        "description": task.description,
        "status": task.status.value,
        "current_step": task.current_step,
        "total_steps": task.total_steps,
        "error": task.error,
        "waiting_confirmation": task.pending_confirmation is not None,
    }


def run_filesystem_command(
    agent: MARSAgent,
    parts: list[str],
    *,
    content: str | None,
    destination: str | None,
    new_name: str | None,
    overwrite: bool,
    encoding: str,
) -> int:
    if len(parts) < 2:
        print("Error: missing filesystem operation")
        return 2
    operation = parts[1]
    path = parts[2] if len(parts) > 2 else "."
    arguments: dict[str, object]
    names = {
        "list": "list_directory", "read": "read_file", "info": "file_info",
        "create-file": "create_file", "write-file": "write_file",
        "copy": "copy_file", "move": "move_file", "rename": "rename_file",
        "delete": "delete_file", "mkdir": "create_directory", "rmdir": "delete_directory",
    }
    name = names.get(operation)
    if name is None:
        print(f"Error: unknown filesystem operation: {operation}")
        return 2
    if name in {"list_directory", "read_file", "file_info", "create_file", "write_file", "delete_file", "create_directory", "delete_directory"}:
        arguments = {"path": path}
    elif name in {"copy_file", "move_file"}:
        if destination is None:
            print("Error: --destination is required")
            return 2
        arguments = {"source": path, "destination": destination, "overwrite": overwrite}
    else:
        if new_name is None:
            print("Error: --new-name is required")
            return 2
        arguments = {"path": path, "new_name": new_name}
    if name in {"read_file"}:
        arguments["encoding"] = encoding
    if name in {"create_file", "write_file"}:
        if name == "write_file" and content is None:
            print("Error: --content is required")
            return 2
        arguments["content"] = content or ""
        if name == "write_file":
            arguments["overwrite"] = overwrite

    result = agent.execute_tool(name, arguments)
    if result.status.value == "confirmation_required":
        print(json.dumps(result.as_dict(), indent=2))
        answer = input("Confirm this operation? [y/N] ").strip().lower()
        if answer not in {"y", "yes"}:
            return 0
        result = agent.execute_tool(name, arguments, confirmation_approved=True)
    print(json.dumps(result.as_dict(), indent=2, default=str))
    return 0 if result.success else 2


def _memory_dict(memory: object) -> dict[str, object]:
    values = asdict(memory)
    for key in ("category", "importance"):
        values[key] = values[key].value
    for key in ("created_at", "updated_at", "last_accessed_at", "archived_at"):
        if values[key] is not None:
            values[key] = values[key].isoformat()
    return values


def run_memory_command(
    agent: MARSAgent,
    parts: list[str],
    *,
    category: str | None,
    content: str | None,
    source: str,
    importance: str | None,
    tags: list[str],
    project: str | None,
) -> int:
    if len(parts) < 2:
        print("Error: missing memory operation")
        return 2
    operation = parts[1]
    try:
        if operation == "list":
            memories = agent.memory_store.search(  # type: ignore[union-attr]
                category=MemoryCategory(category) if category else None,
                tags=tuple(tags), project_id=project, active=None,
            )
            print(json.dumps([_memory_dict(memory) for memory in memories], indent=2))
            return 0
        if operation == "stats":
            store = agent.memory_store
            print(json.dumps({"total": store.count(active=None), "active": store.count(active=True), "archived": store.count(active=False)}, indent=2))  # type: ignore[union-attr]
            return 0
        if operation == "save":
            if category is None or content is None:
                print("Error: memory save requires --category and --content")
                return 2
            memory = agent.remember(
                content,
                MemoryCategory(category),
                source=source,
                importance=Importance(importance or Importance.NORMAL),
                tags=tuple(tags),
                project_id=project,
            )
            print(json.dumps(_memory_dict(memory), indent=2))
            return 0
        if operation == "search":
            query = " ".join(parts[2:]) or None
            memories = agent.recall(
                query,
                category=MemoryCategory(category) if category else None,
                source=source if source != "user" else None,
                tags=tuple(tags),
                active=None,
                project_id=project,
            )
            print(json.dumps([_memory_dict(memory) for memory in memories], indent=2))
            return 0
        if len(parts) < 3:
            print("Error: memory operation requires an ID")
            return 2
        memory_id = parts[2]
        if operation == "get":
            memory = agent.get_memory(memory_id)
            if memory is None:
                print(json.dumps({"error": "Memory not found", "id": memory_id}))
                return 2
            print(json.dumps(_memory_dict(memory), indent=2))
            return 0
        if operation == "archive":
            print(json.dumps(_memory_dict(agent.archive_memory(memory_id)), indent=2))
            return 0
        if operation == "restore":
            print(json.dumps(_memory_dict(agent.memory_store.restore(memory_id)), indent=2))  # type: ignore[union-attr]
            return 0
        if operation == "delete":
            deleted = agent.delete_memory(memory_id)
            print(json.dumps({"deleted": deleted, "id": memory_id}, indent=2))
            return 0 if deleted else 2
        if operation == "update":
            if content is None:
                print("Error: memory update requires --content")
                return 2
            changes: dict[str, object] = {"content": content}
            if category:
                changes["category"] = MemoryCategory(category)
            if importance:
                changes["importance"] = Importance(importance)
            if tags:
                changes["tags"] = tuple(tags)
            if project is not None:
                changes["project_id"] = project
            updated = agent.memory_store.update_fields(  # type: ignore[union-attr]
                memory_id, **changes
            )
            print(json.dumps(_memory_dict(updated), indent=2))
            return 0
        print(f"Error: unknown memory operation: {operation}")
        return 2
    except (ValueError, KeyError, RuntimeError) as error:
        print(json.dumps({"error": str(error)}))
        return 2


def run_llm_command(manager: ProviderManager, parts: list[str]) -> int:
    operation = parts[1] if len(parts) > 1 else "status"
    try:
        if operation == "connect-openai":
            manager.connect_openai()
        elif operation == "disconnect-openai":
            manager.disconnect_openai()
        elif operation != "status":
            print(f"Error: unknown llm operation: {operation}")
            return 2
    except LLMProviderError as error:
        print(f"LLM configuration error: {error}", file=sys.stderr)
        return 2
    status = manager.status()
    print(
        f"Active provider: {status['active_provider']}\n"
        f"Local model: {status['local_model']}\n"
        f"OpenAI: {status['openai']}"
    )
    return 0


def run_voice_command(agent: MARSAgent, parts: list[str], settings: Settings) -> int:
    if len(parts) < 2 or parts[1] == "status":
        verifier = create_speaker_verifier(settings.speaker_profile_path, threshold=settings.speaker_verification_threshold, model=settings.speaker_model)  # type: ignore[arg-type]
        print(voice_status(settings.voice_enabled, settings.wake_word, settings.stt_provider, settings.tts_provider, hands_free=settings.hands_free_enabled, enrolled=verifier.is_enrolled()))
        return 0
    operation = parts[1]
    # Removing the local profile must remain possible even if optional audio
    # packages are not installed or an audio device is unavailable.
    if operation == "clear-owner":
        create_speaker_verifier(settings.speaker_profile_path, threshold=settings.speaker_verification_threshold, model=settings.speaker_model).clear_owner_voice()  # type: ignore[arg-type]
        print("Owner voice profile removed")
        return 0
    if operation == "diagnose":
        # This is deliberately a readiness check: it opens no recording
        # stream, captures no audio, and never sends text to an LLM.
        try:
            microphone = SoundDeviceMicrophone(
                max_duration=settings.max_voice_recording_seconds,
                max_audio_bytes=settings.max_voice_audio_bytes,
                device=settings.voice_microphone_device,
            )
            microphone.start(); microphone.stop()
            FasterWhisperSpeechToText(settings.stt_model, max_audio_bytes=settings.max_voice_audio_bytes, language=settings.voice_language, allow_model_download=settings.stt_allow_model_download)._get_model()
            WindowsLocalTextToSpeech(settings.tts_voice)._get_engine()
            verifier = create_speaker_verifier(settings.speaker_profile_path, threshold=settings.speaker_verification_threshold, model=settings.speaker_model)  # type: ignore[arg-type]
            model_reachable = False
            if settings.local_model:
                try:
                    with urlopen(f"{settings.local_base_url.rstrip('/')}/models", timeout=5) as response:
                        models = json.loads(response.read().decode("utf-8")).get("data", [])
                    model_reachable = any(isinstance(item, dict) and item.get("id") == settings.local_model for item in models)
                except (URLError, OSError, ValueError, json.JSONDecodeError):
                    model_reachable = False
            print(json.dumps({
                "voice_enabled": settings.voice_enabled,
                "microphone": "ready", "stt_provider": settings.stt_provider,
                "stt_model": settings.stt_model, "stt": "ready", "tts_provider": settings.tts_provider,
                "tts": "ready", "wake_word": settings.wake_word,
                "owner_voice_enrolled": verifier.is_enrolled(), "local_llm_provider": "local",
                "local_model": settings.local_model or "not configured",
                "local_endpoint": settings.local_base_url, "local_model_reachable": model_reachable,
            }, indent=2))
            return 0
        except (ValueError, RuntimeError) as error:
            print(f"Voice diagnostic error: {error}", file=sys.stderr)
            return 2
    try:
        pipeline = create_voice_pipeline(
            settings,
            lambda text: agent.chat_with_tools(
                text,
                confirmation_handler=confirm_tool_call,
                max_tool_calls=settings.max_tool_calls,
                max_rounds=settings.max_execution_rounds,
                max_result_size=settings.max_tool_result_size,
            ).message.content,
        )
        if operation == "test": print(pipeline.push_to_talk())
        elif operation == "wake-test": print(pipeline.wake_word_push_to_talk())
        elif operation == "enroll":
            if not settings.voice_enabled:
                raise ValueError("Set MARS_VOICE_ENABLED=true before enrollment")
            verifier = create_speaker_verifier(settings.speaker_profile_path, threshold=settings.speaker_verification_threshold, model=settings.speaker_model)  # type: ignore[arg-type]
            phrases = (
                "ARISE MARS, this is my owner voice.",
                "MARS, please prepare my local assistant.",
                "My voice unlocks only my local MARS assistant.",
            )
            if settings.speaker_model.casefold() == "ecapa":
                phrases += (
                    "ARISE, I am the owner of this MARS assistant.",
                    "MARS, listen only to my verified voice.",
                )
            duration = min(settings.speech_timeout, 8.0)
            samples = []
            print("Owner voice enrollment starting. Microphone is being prepared.", flush=True)
            print(f"You will record {len(phrases)} samples, about {duration:g} seconds each. Raw audio stays in memory only.", flush=True)
            pipeline.enable()
            for index, phrase in enumerate(phrases, start=1):
                print(f"Sample {index}/{len(phrases)} — get ready. Please say: {phrase}", flush=True)
                print("Recording now — please speak.", flush=True)
                try:
                    pipeline.microphone.start()
                    audio = pipeline.microphone.capture(duration)
                finally:
                    pipeline.microphone.stop()
                print("Recording complete. Processing...", flush=True)
                try:
                    verifier.validate_enrollment_sample(audio)
                except ValueError as error:
                    print(f"Sample {index}/{len(phrases)} rejected: {error}", flush=True)
                    raise ValueError(f"Enrollment stopped; retry from Sample 1. {error}") from None
                samples.append(audio)
                print(f"Sample {index}/{len(phrases)} accepted.", flush=True)
                if index < len(phrases):
                    print("Next sample required. Wait for the next recording prompt.", flush=True)
            verifier.enroll_owner_voice(samples)
            print("Owner voice enrollment complete. Raw recordings were discarded; only the local profile was saved.", flush=True)
        else: print("Error: voice operation must be status, diagnose, test, wake-test, enroll, or clear-owner"); return 2
        return 0
    except (ValueError, VoicePipelineError, RuntimeError) as error:
        print(f"Voice error: {error}", file=sys.stderr)
        return 2


def run_startup_command(parts: list[str]) -> int:
    operation = parts[1] if len(parts) > 1 else "status"
    if operation == "status": print(json.dumps({"enabled": startup_launcher_path().exists(), "launcher": str(startup_launcher_path())}, indent=2)); return 0
    if operation == "enable":
        path = enable_startup(parts[2] if len(parts) > 2 else None); print(json.dumps({"enabled": True, "launcher": str(path)}, indent=2)); return 0
    if operation == "disable": print(json.dumps({"disabled": disable_startup()}, indent=2)); return 0
    print("Error: startup operation must be status, enable [MARS.exe], or disable"); return 2


def main() -> int:
    try:
        settings = Settings.from_environment()
    except (LLMProviderError, ValueError) as error:
        print(f"LLM configuration error: {error}", file=sys.stderr)
        return 2
    configure_logging(settings.log_level)
    args = build_parser().parse_args()
    manager = ProviderManager(settings)

    # These status/control commands intentionally do not construct a provider,
    # open a database, or activate voice hardware.
    if args.command and args.command[0] == "llm":
        return run_llm_command(manager, args.command)
    if args.command and args.command[0] == "desktop":
        if len(args.command) > 1 and args.command[1] != "serve":
            print(f"Error: unknown desktop operation: {args.command[1]}")
            return 2
        from mars.desktop import serve
        serve()
        return 0
    if args.command and args.command[0] == "startup":
        return run_startup_command(args.command)
    if args.command and args.command[0] == "upgrade":
        return run_upgrade_command(args.command)
    if args.command and args.command[0] == "voice" and len(args.command) <= 1:
        print(voice_status(settings.voice_enabled, settings.wake_word, settings.stt_provider, settings.tts_provider))
        return 0

    try:
        # Preserve explicit legacy/test provider settings while production
        # configuration defaults to the manager's local state.
        provider = manager if settings.llm_provider == "local" else create_llm_provider(settings)
    except (LLMProviderError, ValueError) as error:
        print(f"LLM configuration error: {error}", file=sys.stderr)
        return 2
    filesystem = FilesystemService(
        settings.allowed_roots,
        FilesystemLimits(
            settings.max_file_read_size,
            settings.max_file_write_size,
            settings.max_directory_entries,
        ),
    )
    windows_agent = WindowsAgent(
        limits=WindowsLimits(
            max_processes=settings.max_directory_entries,
            max_windows=settings.max_directory_entries,
            clipboard_enabled=settings.windows_clipboard_enabled,
        )
    )
    vision_service = VisionService(
        MockVisionProvider(),
        permission=VisionPermission.ALLOWED if settings.vision_enabled else VisionPermission.DISABLED,
        limits=VisionLimits(settings.max_image_bytes, settings.max_image_width, settings.max_image_height, max_requests=settings.vision_max_requests, max_response_characters=settings.vision_max_response_characters, max_operation_seconds=settings.vision_timeout_seconds),
    )
    browser_service = BrowserService(
        MockBrowserProvider(),
        BrowserLimits(
            settings.max_browser_navigation,
            settings.max_browser_clicks,
            settings.max_browser_text_entries,
            max_extracted_text=settings.max_browser_extracted_text,
            max_operation_seconds=settings.browser_operation_timeout_seconds,
        ),
    )
    agent = MARSAgent(
        provider=provider,
        registry=create_default_registry(
            filesystem,
            windows_agent,
            settings.allowed_applications,
            vision_service,
            browser_service,
        ),
        allowed_permissions=settings.allowed_permissions,
        memory_store=SQLiteMemoryStore(settings.data_dir / "mars.db"),
        context_assembler=ContextAssembler(
            MemoryRetriever(SQLiteMemoryStore(settings.data_dir / "mars.db")),
            ContextPolicy(
                max_memories=settings.max_context_memories,
                max_context_characters=settings.max_context_characters,
            ),
        ),
    )
    if args.message:
        try:
            if settings.llm_provider == "local" and manager.handle_owner_command(args.message):
                return run_llm_command(manager, ["llm", "status"])
            print(agent.chat_with_tools(
                args.message,
                confirmation_handler=confirm_tool_call,
                max_tool_calls=settings.max_tool_calls,
                max_rounds=settings.max_execution_rounds,
                max_result_size=settings.max_tool_result_size,
            ).message.content)
        except LLMProviderError as error:
            print(f"LLM provider error: {error}", file=sys.stderr)
            return 2
        return 0
    if args.command:
        if args.command[0] == "voice":
            return run_voice_command(agent, args.command, settings)
        if args.command[0] == "memory":
            return run_memory_command(
                agent,
                args.command,
                category=args.category,
                content=args.content,
                source=args.source,
                importance=args.importance,
                tags=args.tag,
                project=args.project,
            )
        if args.command[0] == "task":
            return run_task_command(agent, args.command, settings)
        if args.command[0] == "workflow": return run_workflow_command(agent, args.command, settings)
        if args.command[0] == "schedule": return run_schedule_command(agent, args.command, settings)
        if args.command[0] == "service": return run_service_command(agent, args.command, settings)
        if args.command[0] in {"health", "status"}: return run_service_command(agent, ["service", "health"], settings)
        if args.command[0] in {"fs", "filesystem"}:
            return run_filesystem_command(
                agent,
                args.command,
                content=args.content,
                destination=args.destination,
                new_name=args.new_name,
                overwrite=args.overwrite,
                encoding=args.encoding,
            )
        return run_tool_command(agent, args.command)

    print(f"{settings.app_name} Foundation. Type 'exit' to quit.")
    while True:
        try:
            prompt = input("You: ")
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if prompt.strip().lower() in {"exit", "quit"}:
            return 0
        try:
            parts = shlex.split(prompt)
            if parts and parts[0] == "tool":
                run_tool_command(agent, parts)
            elif settings.llm_provider == "local" and manager.handle_owner_command(prompt):
                run_llm_command(manager, ["llm", "status"])
            else:
                print(f"MARS: {agent.chat_with_tools(
                    prompt,
                    confirmation_handler=confirm_tool_call,
                    max_tool_calls=settings.max_tool_calls,
                    max_rounds=settings.max_execution_rounds,
                    max_result_size=settings.max_tool_result_size,
                ).message.content}")
        except (LLMProviderError, ValueError) as error:
            print(f"Error: {error}")


if __name__ == "__main__":
    raise SystemExit(main())
