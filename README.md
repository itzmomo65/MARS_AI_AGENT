# MARS

MARS is a modular, local-first personal AI platform. This repository currently contains the verified **Foundation, Phases 2-16, Phase 17 Local-First AI + Optional OpenAI, and Phase 18 Real Local Voice adapters**.

## Foundation scope

Implemented:

- Python 3.11+ package structure
- Environment-backed configuration
- Shared chat and tool data models
- Provider-independent `LLMProvider` interface
- Deterministic `MockLLMProvider`
- Permission-aware `Tool` interface and `ToolRegistry`
- Basic `MARSAgent` orchestration boundary
- CLI with interactive and one-shot modes
- Logging configuration
- Standard-library runtime dependencies
- Foundation tests
- Extensible tool interface with metadata and input validation
- Central tool registry with discovery and duplicate protection
- Structured execution statuses for success, failure, validation, permissions, and confirmation
- Safe demonstration tools: `echo`, `calculator`, `time`, and `system_info`
- Registry-backed CLI tool commands
- Provider-independent `MemoryStore` abstraction
- SQLite-backed persistent memory with lifecycle operations
- Controlled categories, importance, tags, metadata, and sensitive-content validation
- Local-first LLM routing with an optional, explicitly selected OpenAI-compatible provider
- Short-lived conversation context with a controlled system prompt
- Explicit, permission-gated vision analysis with ephemeral image handling
- Mock browser provider with bounded navigation and untrusted page data
- Provenance-aware context assembly and deterministic memory ranking
- Optional Windows screen capture and OpenAI-compatible vision adapter
- Optional Playwright browser adapter with mock fallback
- Bounded task/workflow manager with checkpoints and confirmation states

Not implemented yet: arbitrary terminal execution, unrestricted autonomous execution, self-modification, Android, and multi-device communication. Real local provider and voice adapters require their configured local runtimes and optional voice dependencies.

## Quick start

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m unittest discover -s tests -v
python -m mars --message "Hello MARS"
```

## Phase 2 Tool System

The execution boundary is:

```text
MARS Core -> ToolRegistry -> Tool -> ToolResult
```

The lifecycle is: request a named tool, look it up in the registry, validate the input schema, check its declared permission, execute it when allowed, and return a structured result. Tool metadata is available through registry discovery and is suitable for future planner or LLM function schemas without coupling providers to tool implementations.

Every tool declares a name, description, version, input schema, output schema, permission level, and optional metadata. New tools can be added by implementing `Tool` and registering an instance; the core does not need a new command branch for each tool.

### Permission model

- `safe`: executes directly when included in the agent's allowed permissions.
- `user_confirmation`: returns `confirmation_required` and never executes automatically.
- `privileged`: returns `permission_denied` in Phase 2; privileged execution is disabled by default.

Tool results expose `tool_name`, `status`, `success`, `data`, `error`, and execution metadata. Unknown tools, malformed inputs, validation failures, confirmation requests, permission denials, and execution errors are returned structurally instead of crashing the process.

### Safe tools

- `echo`: returns a message unchanged.
- `calculator`: evaluates basic arithmetic through a restricted AST evaluator; it never uses `eval()`.
- `time`: returns local system time as ISO text and timezone.
- `system_info`: returns operating system, platform, and Python version only.

CLI examples:

```powershell
python -m mars tool list
python -m mars tool echo "Hello MARS"
python -m mars tool calculate 25 + 75
python -m mars tool time
python -m mars tool system-info
```

The CLI has no arbitrary shell, PowerShell, filesystem, browser, or process-execution command.

## Phases 14-16: Real Vision, Browser, and Tasks

`WindowsScreenCapture` is an explicit one-shot optional adapter using Pillow when installed. `OpenAICompatibleVisionProvider` accepts an image and prompt behind `VisionProvider`; mock mode remains the default and missing runtime/configuration errors are isolated. Vision stays permission-gated, bounded, ephemeral, and never authorizes computer actions.

`PlaywrightBrowserProvider` is an optional adapter behind `BrowserProvider`. It supports controlled navigation, title/text/link/element inspection, back/forward, click, text entry, and close. Playwright is not required for tests or mock mode. Browser reads are safe; mutations remain confirmation-required and bounded. Web content is untrusted data.

`TaskManager` executes validated `Plan` steps sequentially through `MARSAgent.execute_tool`. Tasks track status, step results, checkpoints, events, retries, limits, cancellation, and external confirmation waits. They do not automatically write long-term memory, store screenshots, or contain credentials.

Run the deterministic task demo:

```powershell
python -m mars task demo
```

## Phase 3 Memory System

Memory follows a provider-independent boundary:

```text
MARSAgent -> MemoryStore -> SQLiteMemoryStore
```

`MemoryRecord` contains an ID, content, category, source, timestamps, importance, tags, metadata, active state, and archive timestamp. The initial categories are `short_term`, `long_term`, `project`, `development`, and `system`. Importance is `low`, `normal`, or `high`.

SQLite stores records in `memories` and normalized tags in `memory_tags`, with indexes for category, source, active state, and tags. All SQL values are parameterized. The abstraction leaves room for future vector, remote, or hybrid stores without coupling MARS Core to SQLite.

Memory lifecycle operations are create, retrieve, list, structured search, update, archive, and explicit permanent delete. Archived records remain stored and can be queried with `active=False` or `active=None`.

CLI examples:

```powershell
python -m mars memory save --category long_term --content "The project is called MARS" --tag project
python -m mars memory list
python -m mars memory search MARS
python -m mars memory get <memory-id>
python -m mars memory archive <memory-id>
python -m mars memory delete <memory-id>
```

Memory is intentional and explicit. The system does not automatically persist conversations, scan private files, collect browser history, or store passwords, tokens, API keys, credentials, or private keys. Credential-like content is rejected by the current record policy.

Semantic search, embeddings, vector databases, cloud synchronization, and remote memory are future extension points only.

## Phase 4 LLM Integration

MARS Core depends only on `LLMProvider`. Available implementations are:

- `mock`: deterministic, offline, and used by default.
- `openai_compatible`: a standard-library HTTP provider for OpenAI-compatible local or remote endpoints.

The real provider sends requests to `/chat/completions`, converts responses into MARS models, supports usage metadata, and maps timeout, connection, authentication, rate-limit, configuration, and malformed-response failures to sanitized provider errors. No vendor SDK is required.

Configure real-provider mode through environment variables:

```powershell
$env:MARS_LLM_PROVIDER = "openai_compatible"
$env:MARS_LLM_MODEL = "your-model"
$env:MARS_LLM_BASE_URL = "http://localhost:11434/v1"
$env:MARS_LLM_API_KEY = "your-key-if-required"
$env:MARS_LLM_TIMEOUT = "30"
$env:MARS_LLM_TEMPERATURE = "0.2"
$env:MARS_LLM_REQUIRE_API_KEY = "false"
python -m mars --message "Hello MARS"
```

Local endpoints may omit an API key. Set `MARS_LLM_REQUIRE_API_KEY=true` when the endpoint requires one. Missing or invalid real-provider configuration fails clearly without printing credentials.

MARS keeps the current conversation in process memory only. It sends the controlled system instruction and available tool definitions as context, but it does not automatically execute tool calls or write conversations into the Phase 3 memory store.

The LLM is a reasoning component, not an unrestricted system controller. Model output cannot bypass tool permissions, execute shell commands, control the computer, or perform autonomous actions in this phase.

## Phase 17: Local-First AI + Optional OpenAI

MARS now starts in `LOCAL` provider state.  Configure an Ollama-compatible
local runtime with `MARS_LOCAL_BASE_URL` (default:
`http://localhost:11434/v1`) and `MARS_LOCAL_MODEL`; no API key or internet
connection is required.  Failure of the local provider never triggers an
OpenAI fallback.

OpenAI is optional and disabled until the owner explicitly connects it. Set
`MARS_OPENAI_BASE_URL`, `MARS_OPENAI_MODEL`, and `MARS_OPENAI_API_KEY`, then
use `python -m mars llm connect-openai` in an attended session. Use
`python -m mars llm disconnect-openai` to return to local mode. Provider
status never displays API keys:

```powershell
python -m mars llm status
```

Provider selection only changes the source of model responses. The planner,
ToolRegistry, permissions, confirmations, and execution limits remain outside
the provider boundary.

## Phases 8-10: Windows, Computer Interaction, and Voice

### Phase 8 Windows Agent

`WindowsAgent` is a separate capability boundary. Its registered tools are limited to system/OS information, read-only process and window inspection, active-window inspection, and optionally clipboard reads. Adapters are injected, so unsupported capabilities return structured errors instead of using hidden OS access. Application launching is available only for explicitly configured allowlisted names and requires confirmation; process termination and system modification are not implemented.

### Phase 9 Computer Interaction

`ComputerInteraction` depends on replaceable UI Automation, screenshot, and input adapters. It prefers semantic element identifiers and control state over coordinates. UI invocation and text entry require confirmation through the existing tool boundary, action counts and input length are bounded, and screenshots are explicit ephemeral results. There is no keylogging, hidden capture, UAC bypass, UIPI bypass, or automatic screenshot upload.

### Phase 10 Voice and Wake Word

Voice is interface-first and disabled by default. `VoicePipeline` provides microphone states, configurable wake word detection, push-to-talk, replaceable STT/TTS providers, explicit enable/disable, and transient processing. Mock STT/TTS providers support offline tests. Audio is not stored, raw audio is not logged, and voice input has exactly the same permissions and confirmation requirements as typed input.

Check the non-activating voice status with:

```powershell
python -m mars voice
```

No Android, vision, remote control, hidden background recording, or always-on microphone service is included.

## Phase 18: Real Local Voice

Voice is still disabled by default and remains attended push-to-talk only.
Install optional local adapters with `pip install .[voice]`, then configure
`MARS_STT_PROVIDER=local`, `MARS_STT_MODEL` (for example a locally available
small model), and `MARS_TTS_PROVIDER=local`. The optional adapters use
sounddevice, faster-whisper on CPU, and pyttsx3 respectively; they are loaded
only when voice is explicitly used. They never send audio to OpenAI or store
raw microphone audio. `python -m mars voice` only prints configuration/status
and never starts recording. `python -m mars voice test` is the explicitly
attended, bounded push-to-talk path; it requires `MARS_VOICE_ENABLED=true` and
still sends any requested tools through the normal confirmation boundary.

## Phases 19–21: Persistent Memory, Bounded Tasks, and Desktop UI

Phase 19 extends the local SQLite memory store with project identifiers,
last-access timestamps, deterministic local ranking, archive restore, and
aggregate counts. Memory is still explicit: MARS does not persist every chat.
Use `python -m mars memory stats`, `memory list --project <id>`, and
`memory restore <id>` for attended memory control.

Phase 20 persists task metadata and safe checkpoint summaries in `tasks.db`.
The planner produces validated plan data only; `TaskManager` remains the only
route to ToolRegistry execution, permissions, confirmations, retries, and
limits. Use `python -m mars task list` and `python -m mars task status <id>`
to inspect task history. Tool output is deliberately not stored in task
history.

Phase 21 provides an optional local desktop boundary. Start its loopback-only
API with `python -m mars desktop serve`; it refuses non-loopback binding and
does not provide shell or arbitrary filesystem endpoints. The separate React
frontend is in `desktop/frontend`. To run it, install dependencies there and
use `npm run dev`; it communicates only with the local MARS API at `/api`.
The frontend never contacts an LLM provider directly and cannot authorize a
tool confirmation.

## Phase 11 Vision

## Phase 22: Windows Application Control

## Phases 26–27: Workflows and Scheduling

`WorkflowExecutor` persists named, validated plans in the existing local task
database and delegates execution entirely to `TaskManager`. A workflow cannot
grant permissions or approve confirmation; checkpoints and status are retained
without raw tool output. Use `python -m mars workflow demo`, `workflow list`,
and `workflow status <id>`.

`SchedulerService` is persistent but deliberately manual in this phase: no
background thread or hidden service is started. It supports timezone-aware
one-time, daily, weekly, and weekday reminders or workflow runs via
`python -m mars schedule demo`, `schedule list`, and `schedule run-due`.
Due workflows requiring confirmation enter a waiting state; they are never
approved by the scheduler. Missed/backlog execution is capped per manual run.

Windows application control is local, adapter-based, and allowlist-only.
Launching, switching applications, invoking UI controls, and entering text are
confirmation-gated registry tools. UI input checks the active application's
identifier plus action and input-size limits before calling the injected
adapter. Adapter calls exceeding the configured action-time limit return a
structured failure. There is no shell execution, arbitrary paths, registry modification,
elevation, process termination, keylogging, hidden desktop control, or
persistence. Tests use fakes and never control a real application.

## Phases 23–25: Advanced Voice, Screen Understanding, and Controlled Web

Voice remains local-first and attended. It supports bounded push-to-talk and a
single attended wake-word check; neither creates a background listener nor
retains audio. Microphone device, STT language/model, TTS voice, and time
limits are configurable.

Screen descriptions are explicit, confirmation-gated, ephemeral vision
requests. They are rate-, image-, response-, and elapsed-time bounded; vision
analysis can add active-window context but never controls the computer.

Browser sessions remain tool-mediated: HTTP(S) navigation, page text, links,
title, and URL are untrusted reads; clicks, text entry, and closing a session
require confirmation. Navigation, page size, result size, action counts, and
elapsed time are bounded.

Vision uses `ScreenCapture -> permission -> image validation -> VisionProvider -> VisionResult`. The provider and capture interfaces are replaceable, and `MockVisionProvider` supports deterministic tests. Image size, dimensions, and format are bounded; vision is disabled by default; captures are ephemeral and are never logged or automatically stored in SQLite memory. The `inspect_screen` registry tool requires external confirmation.

## Phase 12 Controlled Browser

Browser access uses `BrowserProvider` and `BrowserService` adapters. Mock navigation, page title/text, links, elements, back/forward, click, and text entry are available through registered tools. Reads are safe; clicks and text entry require confirmation. Navigation, click, text, and extracted-text limits prevent uncontrolled loops. Page content is untrusted data and cannot override MARS instructions, permissions, or confirmation rules. Credentials, cookies, access-control bypass, suspicious downloads, automatic uploads, financial actions, and arbitrary shell access are not implemented.

## Phase 13 Advanced Memory and Context

`ContextAssembler` combines bounded current-session conversation with optional `MemoryRetriever` results. Memory ranking is deterministic and explainable using keyword overlap, category filtering, importance, and recency. Each `ContextItem` includes provenance such as `conversation`, `memory`, `browser`, `vision`, or `tool_result`, plus a trust marker. External content is untrusted. Context size and memory counts are bounded, and conversations are never automatically written to long-term memory.

## Phases 5-7: Controlled Actions, Planning, and Tool Calling

These stages preserve the authority boundary:

```text
LLM request -> validation -> permission -> confirmation -> ToolRegistry -> ToolResult -> LLM
```

### Phase 5 filesystem sandbox

Filesystem capabilities are registered tools backed by `FilesystemService`. Access is limited to `MARS_ALLOWED_ROOTS`; when unset, the application data directory is the only root. Paths are resolved immediately before operations, traversal and resolved symlink escapes are rejected, and read/write/directory-entry limits are configurable.

Safe operations are `list_directory`, `read_file`, and `file_info`. File creation, writes, copy, move, rename, deletion, and directory mutation require `USER_CONFIRMATION`. The service never invokes a shell, PowerShell, subprocess, or file contents as code. Directory deletion is non-recursive.

CLI examples:

```powershell
python -m mars fs list .
python -m mars fs read notes.txt
python -m mars fs create-file notes.txt --content "MARS"  # prompts for approval
```

### Phase 6 planning

`Plan` and `PlanStep` represent intended work without executing it. `PlanValidator` checks registered tools, schemas and types, dependencies, cycles, limits, permissions, and sandbox paths. `LLMPlanner` accepts structured JSON only and rejects malformed output. A plan remains `awaiting_execution` until a later execution layer handles it.

### Phase 7 controlled tool calling

`ToolCallRequest` is provider-independent. `ToolCallingEngine` validates each model request, executes only through `MARSAgent` and `ToolRegistry`, returns bounded `ToolResult` feedback, and supports sequential calls with maximum call, round, repeated-call, and result-size limits. Confirmation callbacks are application-owned; model text cannot approve its own destructive operation.

Tool results are treated as untrusted data. They cannot override system rules, permissions, or confirmation policy. No arbitrary shell, PowerShell, browser, keyboard, mouse, remote-device, code-execution, or self-modification capability exists in these phases.

The runtime has no required third-party dependencies. Install the project in editable mode when you want to use the `mars` command:

```powershell
python -m pip install -e .
```

## Configuration

Copy `.env.example` to `.env` for reference and provide values through the process environment. Foundation does not load `.env` files automatically, avoiding an extra dependency.

Supported variables:

- `MARS_APP_NAME`
- `MARS_LLM_PROVIDER`
- `MARS_LLM_MODEL`
- `MARS_LLM_BASE_URL`
- `MARS_LLM_API_KEY`
- `MARS_LLM_TIMEOUT`
- `MARS_LLM_TEMPERATURE`
- `MARS_LLM_REQUIRE_API_KEY`
- `MARS_LOG_LEVEL`
- `MARS_DATA_DIR`
- `MARS_ALLOWED_PERMISSIONS` (`safe`, `confirm`, `privileged`)
- `MARS_ALLOWED_ROOTS`
- `MARS_MAX_FILE_READ_SIZE`
- `MARS_MAX_FILE_WRITE_SIZE`
- `MARS_MAX_DIRECTORY_ENTRIES`
- `MARS_MAX_TOOL_CALLS`
- `MARS_MAX_EXECUTION_ROUNDS`
- `MARS_MAX_TOOL_RESULT_SIZE`
- `MARS_ALLOWED_APPLICATIONS`
- `MARS_WINDOWS_CLIPBOARD_ENABLED`
- `MARS_WINDOWS_MAX_UI_ACTIONS`
- `MARS_WINDOWS_MAX_UI_INPUT_LENGTH`
- `MARS_WINDOWS_UI_ACTION_TIMEOUT_SECONDS`
- `MARS_VOICE_ENABLED`
- `MARS_WAKE_WORD`
- `MARS_STT_PROVIDER`
- `MARS_TTS_PROVIDER`
- `MARS_TTS_VOICE`
- `MARS_SPEECH_TIMEOUT`
- `MARS_VOICE_MICROPHONE_DEVICE`
- `MARS_STT_LANGUAGE`
- `MARS_VOICE_SILENCE_TIMEOUT`
- `MARS_VISION_ENABLED`
- `MARS_MAX_IMAGE_BYTES`
- `MARS_MAX_IMAGE_WIDTH`
- `MARS_MAX_IMAGE_HEIGHT`
- `MARS_VISION_MAX_REQUESTS`
- `MARS_VISION_TIMEOUT_SECONDS`
- `MARS_VISION_MAX_RESPONSE_CHARACTERS`
- `MARS_MAX_BROWSER_NAVIGATION`
- `MARS_MAX_BROWSER_CLICKS`
- `MARS_MAX_BROWSER_TEXT_ENTRIES`
- `MARS_MAX_BROWSER_EXTRACTED_TEXT`
- `MARS_BROWSER_OPERATION_TIMEOUT_SECONDS`
- `MARS_MAX_CONTEXT_MEMORIES`
- `MARS_MAX_CONTEXT_CHARACTERS`
- `MARS_TASK_MAX_STEPS`
- `MARS_TASK_MAX_TOOL_CALLS`
- `MARS_TASK_MAX_RETRIES`
- `MARS_TASK_MAX_CONFIRMATIONS`
- `MARS_TASK_MAX_OUTPUT_SIZE`

Providers implement `LLMProvider` without coupling the core to a vendor. Never commit a real API key; `.env.example` contains placeholders only.

## Testing

Run the complete suite with:

```powershell
python -m unittest discover -s tests -v
python -m compileall -q mars tests
```

## Project direction

MARS Core and the Windows-side agent will use Python. The future Android agent will use Kotlin. SQLite is the planned initial persistence layer, while REST/WebSocket boundaries remain future extension points. Future phases must be implemented one at a time and verified before proceeding.

## Phases 28–30: Controlled Background Runtime and Laptop Testing

MARS now includes an explicit, foreground background-service loop around the existing scheduler. It is not a Windows Service, does not add a startup entry, and never starts itself. Run one attended cycle with `python -m mars service tick`, inspect `python -m mars service health`, or run the controlled foreground loop with `python -m mars service start` and stop it with Ctrl+C.

Due jobs are persistently claimed before execution. A job discovered as in-flight after an interruption becomes `recovery_required` rather than being replayed. Scheduled workflows still route through `TaskManager` and ToolRegistry. The service passes no confirmation handler, so confirmation, destructive, and privileged operations cannot be auto-approved.

Notifications are local, bounded status summaries for reminders, completed or failed workflows, confirmation waits, and service errors. The default adapter is in-memory/local application delivery; no Windows-toast dependency is required. Notification text is bounded and rejects credential-like fields.

### Laptop Testing Guide

For the next month, use `python -m mars health`, `service health`, `task list`, `workflow list`, and `schedule list` before and after notable runs. Observe attended voice and false wake activations, response and memory usefulness, task/workflow/schedule reliability, notifications, browser and screen behavior, confirmation usability, resource use, crashes, slow responses, and failures. No telemetry is collected automatically.

The React/Vite UI remains a loopback client: start the backend with `python -m mars desktop serve`, then run `npm run dev` from `desktop/frontend`; `python -m mars.desktop.launcher` opens the built local UI in the optional native WebView shell. Build the slim Windows executable after `npm run build` with `python -m PyInstaller --noconfirm --clean packaging/mars-desktop.spec`; validate it non-interactively with `dist/MARS.exe --smoke-test`. When the optional voice extra is installed at build time, the package also includes its focused Windows voice runtime. `MARS.exe --tts-diagnostic` writes a safe, non-secret SAPI diagnostic to `%LOCALAPPDATA%\\MARS\\tts-diagnostic.json`; `MARS.exe --speak-demo` submits one bounded real local SAPI test phrase and exits. The API binds only to loopback and exposes no shell, arbitrary-file, or credential endpoints.

## Owner voice and ARISE hands-free mode

`ARISE` is the configurable default wake word. Hands-free mode is off until the
owner explicitly enrolls three local samples: set `MARS_VOICE_ENABLED=true`,
configure the local voice extra and models, then run `python -m mars voice
enroll`. The profile is a small derived acoustic feature vector at
`MARS_SPEAKER_PROFILE_PATH` (default `data/owner_voice_profile.json`); raw
recordings and transcripts are never retained. Remove it with `python -m mars
voice clear-owner`.

Enrollment is terminal-guided: MARS announces each of three recordings, shows
the distinct phrase to say, prints when recording starts/stops, validates the
sample before moving on, and explains a rejection. Speak each prompted phrase
at a normal volume for the displayed duration. If a sample is rejected, no
profile is created and enrollment must be restarted; raw samples remain only
in memory during that explicit command.

The local acoustic verifier compares the wake sample to the enrolled profile
before a command is captured. It is probabilistic, not perfect biometric
security: tune `MARS_SPEAKER_VERIFICATION_THRESHOLD` and retain the existing
tool confirmation boundary. No LLM authorizes identity.

To create a transparent, user-level startup entry for a packaged executable,
run `python -m mars startup enable <path-to-MARS.exe>`; it creates the visible,
removable Startup-folder command file `MARS Hands-Free.cmd`. Inspect or remove it with
`mars startup status` / `mars startup disable`. It launches MARS with
`--hands-free`, which uses transient bounded microphone chunks only while the
application is running. It never installs a service, changes UAC, or starts
without this explicit configuration.

When `MARS_LOCAL_MODEL` (and optionally `MARS_LOCAL_BASE_URL`) is set while
enabling Startup, the visible launcher copies those non-secret local settings
so login uses the same local model. It never writes API keys or OpenAI
configuration into the launcher. `MARS_LLM_TIMEOUT` is also copied when set;
larger local models may need a longer timeout. Qwen3.5:9B was validated here
with `MARS_LLM_TIMEOUT=180`.

For real hands-free use, install the optional local runtime before packaging:
`python -m pip install .[voice]`. This supplies `sounddevice`,
`faster-whisper`, and `pyttsx3`; configure a locally available Whisper model
via `MARS_STT_MODEL`, a local LLM via `MARS_LOCAL_MODEL`, and the normal
Windows input/output devices. The packaged executable only includes optional
voice modules and their direct native CPU/Windows dependencies when they are
present at packaging time; models are not embedded. The first configured
faster-whisper model download is explicit when `voice diagnose` or voice use
initializes it only if `MARS_STT_ALLOW_MODEL_DOWNLOAD=true`; model data then
remains in the normal local Hugging Face cache. The default is cache-only and
does not make speech-runtime network requests.

Use the non-recording readiness check before enrollment:

```powershell
python -m mars voice diagnose
python -m mars llm status
```

`voice diagnose` verifies the selected microphone can be opened, initializes
the configured local Whisper model, and initializes the installed Windows SAPI
voice. It does not capture or save audio and does not contact an LLM. A fully
hands-free loop additionally requires an explicit owner enrollment and a
configured reachable `MARS_LOCAL_MODEL`. Rebuild the packaged executable only
after `.[voice]` is installed:

```powershell
cd desktop/frontend; npm run build; cd ../..
python -m PyInstaller --noconfirm --workpath voice-package-work --distpath voice-package-output packaging/mars-desktop.spec
```

### Approval-gated self-upgrades

MARS can prepare software changes without editing the active checkout. Use
`python -m mars upgrade propose <description> <patch-file>` to create a
proposal in a dedicated Git worktree. Inspect it with `upgrade show <id>` and
apply it only after explicit owner approval with `upgrade approve <id>`.
Approval runs bounded compilation, tests, frontend build checks, and
`git diff --check`, then commits only the isolated upgrade branch. MARS never
accepts arbitrary shell commands, force-resets, force-pushes, or silently
rewrites its production checkout.
