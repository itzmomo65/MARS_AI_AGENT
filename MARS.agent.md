# MARS capability boundaries

MARS is local-first.  Its normal provider state is `LOCAL`, using the local
HTTP runtime configured by `MARS_LOCAL_BASE_URL` and `MARS_LOCAL_MODEL`.
OpenAI is optional and is selected only through an explicit owner request or
the `llm connect-openai` command.  `llm disconnect-openai` returns to local
mode without removing configuration.

Providers are reasoning-only components.  They cannot bypass the planner,
ToolRegistry, permission checks, confirmation requirements, or execution
limits, and must never receive authority to execute arbitrary code, shell
commands, filesystem actions, or Windows automation directly.

Voice remains disabled by default. The optional `voice` extra provides local
sounddevice microphone input, CPU faster-whisper STT, and Windows SAPI through
pyttsx3. On Windows, the packaged TTS adapter prefers the installed local
System.Speech/SAPI assembly and falls back to pyttsx3 SAPI5. `python -m mars voice diagnose` checks device/STT/TTS readiness
without capturing audio. Hands-free ARISE listening starts only through the
visible packaged launcher with `--hands-free`, after explicit enrollment, and
uses transient bounded chunks only; it does not upload or persist raw audio.

Tasks are bounded and persistent. `TaskManager` is the only task route to
ToolRegistry execution; it records safe checkpoint metadata, enforces limits,
and pauses interrupted in-flight tasks rather than replaying an unknown action.

The desktop API is loopback-only and never exposes credentials, arbitrary
filesystem, or shell endpoints. UI confirmation only sends a decision; backend
ToolRegistry policy remains authoritative.

Windows application control is allowlist-only and adapter-backed. Mutating UI
operations require confirmation and bounded action, input, and elapsed-time
limits. MARS does not
implement cmd/PowerShell execution, registry changes, elevation, process
termination, keylogging, surveillance, hidden control, or persistence.

Voice, screen understanding, and browser sessions follow the same policy path.
Voice has no background listener; screen captures are explicit and ephemeral;
webpage output is untrusted. None of these components can directly invoke a
Windows action or bypass ToolRegistry confirmation.

Workflows are persisted validated plans executed only through `TaskManager`.
Scheduling is manual and bounded in this phase; it neither starts a hidden
service nor approves confirmation-gated jobs. Scheduler and workflow state use
the local task SQLite database and store bounded status/checkpoint metadata.

## Phases 28–30: Background Runtime and Reliability

`BackgroundService` is an opt-in foreground polling loop over `SchedulerService`. It has start, stop, tick, and bounded health information, but is not an installed Windows service and makes no startup persistence changes. A scheduler job receives a durable execution claim before it is run. A claim left running at recovery is marked for human review; MARS never repeats unknown, non-idempotent work automatically.

Notifications are local bounded summaries only. They must never contain API keys, tokens, passwords, cookies, session data, raw audio, or screen content. The service sends no confirmation callback; waiting confirmation is persisted and surfaced for an attended caller. Retries remain limited to safe tool failures and use bounded exponential backoff. No telemetry, keylogging, background microphone, background screenshots, shell execution, privilege escalation, or hidden persistence is implemented.
