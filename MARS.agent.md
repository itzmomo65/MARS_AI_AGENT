# MARS provider and voice boundaries

MARS is local-first.  Its normal provider state is `LOCAL`, using the local
HTTP runtime configured by `MARS_LOCAL_BASE_URL` and `MARS_LOCAL_MODEL`.
OpenAI is optional and is selected only through an explicit owner request or
the `llm connect-openai` command.  `llm disconnect-openai` returns to local
mode without removing configuration.

Providers are reasoning-only components.  They cannot bypass the planner,
ToolRegistry, permission checks, confirmation requirements, or execution
limits, and must never receive authority to execute arbitrary code, shell
commands, filesystem actions, or Windows automation directly.

Voice remains disabled by default.  The optional `voice` extra provides local
push-to-talk microphone input, local faster-whisper STT, and Windows-friendly
local pyttsx3 TTS.  It does not continuously listen, upload audio, or persist
raw microphone audio.
