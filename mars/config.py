"""Environment-backed MARS configuration."""

from dataclasses import dataclass, field
import os
from pathlib import Path

from mars.tools.base import PermissionLevel
from mars.paths import application_data_dir, configured_data_dir, packaged_runtime_configuration


@dataclass(frozen=True)
class Settings:
    app_name: str = "MARS"
    # ``local`` is deliberately the production default.  ``mock`` and the
    # legacy ``openai_compatible`` setting remain supported for tests and
    # existing deployments, but are never selected implicitly.
    llm_provider: str = "local"
    llm_model: str = "mock-v1"
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_timeout: float = 30.0
    llm_temperature: float = 0.2
    llm_require_api_key: bool = False
    local_base_url: str = "http://localhost:11434/v1"
    local_model: str | None = None
    openai_base_url: str | None = None
    openai_model: str | None = None
    openai_api_key: str | None = None
    log_level: str = "INFO"
    data_dir: Path = field(default_factory=application_data_dir)
    allowed_roots: tuple[Path, ...] = field(default_factory=lambda: (application_data_dir(),))
    max_file_read_size: int = 1_048_576
    max_file_write_size: int = 1_048_576
    max_directory_entries: int = 100
    max_tool_calls: int = 5
    max_execution_rounds: int = 5
    max_tool_result_size: int = 16_384
    allowed_applications: frozenset[str] = frozenset()
    windows_clipboard_enabled: bool = False
    windows_max_ui_actions: int = 5
    windows_max_ui_input_length: int = 1_000
    windows_ui_action_timeout_seconds: float = 10.0
    voice_enabled: bool = False
    wake_word: str = "ARISE"
    stt_provider: str = "local"
    stt_model: str = "large-v3-turbo"
    stt_allow_model_download: bool = False
    tts_provider: str = "local"
    tts_voice: str = "default"
    speech_timeout: float = 10.0
    voice_microphone_device: str | int | None = None
    voice_language: str | None = None
    voice_silence_timeout: float = 0.9
    max_voice_recording_seconds: float = 30.0
    max_voice_audio_bytes: int = 10_000_000
    hands_free_enabled: bool = False
    hands_free_listen_seconds: float = 2.0
    speaker_verification_threshold: float = 0.90
    speaker_model: str = "legacy"
    speaker_profile_path: Path | None = None
    vision_enabled: bool = False
    max_image_bytes: int = 5_000_000
    max_image_width: int = 4096
    max_image_height: int = 4096
    vision_max_requests: int = 5
    vision_timeout_seconds: float = 30.0
    vision_max_response_characters: int = 12_000
    max_browser_navigation: int = 10
    max_browser_clicks: int = 10
    max_browser_text_entries: int = 10
    max_browser_extracted_text: int = 20_000
    browser_operation_timeout_seconds: float = 30.0
    max_context_memories: int = 5
    max_context_characters: int = 8_000
    task_max_steps: int = 20
    task_max_tool_calls: int = 30
    task_max_retries: int = 2
    task_max_confirmations: int = 5
    task_max_output_size: int = 16_384
    task_max_execution_seconds: float = 300.0
    retry_backoff_seconds: float = 0.25
    recovery_timeout_seconds: float = 60.0
    service_poll_interval_seconds: float = 30.0
    notification_history_limit: int = 100
    max_scheduled_jobs: int = 100
    max_scheduled_executions_per_interval: int = 10
    allowed_permissions: frozenset[PermissionLevel] = frozenset({PermissionLevel.SAFE})

    @classmethod
    def from_environment(cls) -> "Settings":
        runtime_config = packaged_runtime_configuration()
        def configured(name: str, key: str, default: object) -> object:
            return os.getenv(name) if os.getenv(name) is not None else runtime_config.get(key, default)

        raw_permissions = os.getenv("MARS_ALLOWED_PERMISSIONS", "safe")
        permissions = frozenset(
            PermissionLevel(
                "user_confirmation" if value.strip().lower() == "confirm" else value.strip().lower()
            )
            for value in raw_permissions.split(",")
            if value.strip()
        )
        data_dir = configured_data_dir(os.getenv("MARS_DATA_DIR"))
        raw_roots = os.getenv("MARS_ALLOWED_ROOTS")
        allowed_roots = tuple(
            configured_data_dir(value.strip())
            for value in raw_roots.split(os.pathsep)
            if value.strip()
        ) if raw_roots else (data_dir,)
        allowed_applications = frozenset(
            item.strip().lower()
            for item in os.getenv("MARS_ALLOWED_APPLICATIONS", "").split(",")
            if item.strip()
        )
        return cls(
            app_name=os.getenv("MARS_APP_NAME", "MARS"),
            llm_provider=os.getenv("MARS_LLM_PROVIDER", "local"),
            llm_model=os.getenv("MARS_LLM_MODEL", "mock-v1"),
            llm_base_url=os.getenv("MARS_LLM_BASE_URL") or None,
            llm_api_key=os.getenv("MARS_LLM_API_KEY") or None,
            llm_timeout=float(configured("MARS_LLM_TIMEOUT", "llm_timeout", "180")),
            llm_temperature=float(os.getenv("MARS_LLM_TEMPERATURE", "0.2")),
            llm_require_api_key=os.getenv("MARS_LLM_REQUIRE_API_KEY", "false").lower()
            in {"1", "true", "yes"},
            local_base_url=str(configured("MARS_LOCAL_BASE_URL", "local_base_url", "http://localhost:11434/v1")),
            local_model=str(configured("MARS_LOCAL_MODEL", "local_model", "")).strip() or None,
            openai_base_url=os.getenv("MARS_OPENAI_BASE_URL") or None,
            openai_model=os.getenv("MARS_OPENAI_MODEL") or None,
            openai_api_key=os.getenv("MARS_OPENAI_API_KEY") or None,
            log_level=os.getenv("MARS_LOG_LEVEL", "INFO").upper(),
            data_dir=data_dir,
            allowed_roots=allowed_roots,
            max_file_read_size=int(os.getenv("MARS_MAX_FILE_READ_SIZE", "1048576")),
            max_file_write_size=int(os.getenv("MARS_MAX_FILE_WRITE_SIZE", "1048576")),
            max_directory_entries=int(os.getenv("MARS_MAX_DIRECTORY_ENTRIES", "100")),
            max_tool_calls=int(os.getenv("MARS_MAX_TOOL_CALLS", "5")),
            max_execution_rounds=int(os.getenv("MARS_MAX_EXECUTION_ROUNDS", "5")),
            max_tool_result_size=int(os.getenv("MARS_MAX_TOOL_RESULT_SIZE", "16384")),
            allowed_applications=allowed_applications,
            windows_clipboard_enabled=os.getenv("MARS_WINDOWS_CLIPBOARD_ENABLED", "false").lower() in {"1", "true", "yes"},
            windows_max_ui_actions=int(os.getenv("MARS_WINDOWS_MAX_UI_ACTIONS", "5")),
            windows_max_ui_input_length=int(os.getenv("MARS_WINDOWS_MAX_UI_INPUT_LENGTH", "1000")),
            windows_ui_action_timeout_seconds=float(os.getenv("MARS_WINDOWS_UI_ACTION_TIMEOUT_SECONDS", "10")),
            voice_enabled=str(configured("MARS_VOICE_ENABLED", "voice_enabled", "false")).lower() in {"1", "true", "yes"},
            wake_word=str(configured("MARS_WAKE_WORD", "wake_word", "ARISE")),
            stt_provider=str(configured("MARS_STT_PROVIDER", "stt_provider", "local")),
            stt_model=str(configured("MARS_STT_MODEL", "stt_model", "large-v3-turbo")),
            stt_allow_model_download=os.getenv("MARS_STT_ALLOW_MODEL_DOWNLOAD", "false").lower() in {"1", "true", "yes"},
            tts_provider=str(configured("MARS_TTS_PROVIDER", "tts_provider", "local")),
            tts_voice=str(configured("MARS_TTS_VOICE", "tts_voice", "default")),
            speech_timeout=float(os.getenv("MARS_SPEECH_TIMEOUT", "10")),
            voice_microphone_device=configured("MARS_VOICE_MICROPHONE_DEVICE", "voice_microphone_device", None) or None,
            voice_language=os.getenv("MARS_STT_LANGUAGE") or None,
            voice_silence_timeout=float(os.getenv("MARS_VOICE_SILENCE_TIMEOUT", "0.9")),
            max_voice_recording_seconds=float(os.getenv("MARS_MAX_VOICE_RECORDING_SECONDS", "30")),
            max_voice_audio_bytes=int(os.getenv("MARS_MAX_VOICE_AUDIO_BYTES", "10000000")),
            hands_free_enabled=str(configured("MARS_HANDS_FREE_ENABLED", "hands_free_enabled", "false")).lower() in {"1", "true", "yes"},
            hands_free_listen_seconds=float(os.getenv("MARS_HANDS_FREE_LISTEN_SECONDS", "2")),
            speaker_verification_threshold=float(os.getenv("MARS_SPEAKER_VERIFICATION_THRESHOLD", "0.72" if str(configured("MARS_SPEAKER_MODEL", "speaker_model", "legacy")).casefold() == "ecapa" else "0.90")),
            speaker_model=str(configured("MARS_SPEAKER_MODEL", "speaker_model", "legacy")),
            speaker_profile_path=Path(os.getenv("MARS_SPEAKER_PROFILE_PATH")) if os.getenv("MARS_SPEAKER_PROFILE_PATH") else data_dir / "owner_voice_profile.json",
            vision_enabled=os.getenv("MARS_VISION_ENABLED", "false").lower() in {"1", "true", "yes"},
            max_image_bytes=int(os.getenv("MARS_MAX_IMAGE_BYTES", "5000000")),
            max_image_width=int(os.getenv("MARS_MAX_IMAGE_WIDTH", "4096")),
            max_image_height=int(os.getenv("MARS_MAX_IMAGE_HEIGHT", "4096")),
            vision_max_requests=int(os.getenv("MARS_VISION_MAX_REQUESTS", "5")),
            vision_timeout_seconds=float(os.getenv("MARS_VISION_TIMEOUT_SECONDS", "30")),
            vision_max_response_characters=int(os.getenv("MARS_VISION_MAX_RESPONSE_CHARACTERS", "12000")),
            max_browser_navigation=int(os.getenv("MARS_MAX_BROWSER_NAVIGATION", "10")),
            max_browser_clicks=int(os.getenv("MARS_MAX_BROWSER_CLICKS", "10")),
            max_browser_text_entries=int(os.getenv("MARS_MAX_BROWSER_TEXT_ENTRIES", "10")),
            max_browser_extracted_text=int(os.getenv("MARS_MAX_BROWSER_EXTRACTED_TEXT", "20000")),
            browser_operation_timeout_seconds=float(os.getenv("MARS_BROWSER_OPERATION_TIMEOUT_SECONDS", "30")),
            max_context_memories=int(os.getenv("MARS_MAX_CONTEXT_MEMORIES", "5")),
            max_context_characters=int(os.getenv("MARS_MAX_CONTEXT_CHARACTERS", "8000")),
            task_max_steps=int(os.getenv("MARS_TASK_MAX_STEPS", "20")),
            task_max_tool_calls=int(os.getenv("MARS_TASK_MAX_TOOL_CALLS", "30")),
            task_max_retries=int(os.getenv("MARS_MAX_RETRIES", os.getenv("MARS_TASK_MAX_RETRIES", "2"))),
            task_max_confirmations=int(os.getenv("MARS_TASK_MAX_CONFIRMATIONS", "5")),
            task_max_output_size=int(os.getenv("MARS_TASK_MAX_OUTPUT_SIZE", "16384")),
            task_max_execution_seconds=float(os.getenv("MARS_EXECUTION_TIMEOUT", os.getenv("MARS_TASK_MAX_EXECUTION_SECONDS", "300"))),
            retry_backoff_seconds=float(os.getenv("MARS_RETRY_BACKOFF", "0.25")),
            recovery_timeout_seconds=float(os.getenv("MARS_RECOVERY_TIMEOUT", "60")),
            service_poll_interval_seconds=float(os.getenv("MARS_SERVICE_POLL_INTERVAL", "30")),
            notification_history_limit=int(os.getenv("MARS_NOTIFICATION_HISTORY_LIMIT", "100")),
            max_scheduled_jobs=int(os.getenv("MARS_MAX_SCHEDULED_JOBS", "100")),
            max_scheduled_executions_per_interval=int(os.getenv("MARS_MAX_SCHEDULED_EXECUTIONS_PER_INTERVAL", "10")),
            allowed_permissions=permissions,
        )
