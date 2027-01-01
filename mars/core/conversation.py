"""Short-lived conversation context for one MARS process."""

from mars.models import ChatRequest, Message, Role
from mars.persona import MARS


SYSTEM_PROMPT = (
    MARS + " "
    "You are the user's personal AI assistant. "
    "Do not claim capabilities you do not have or pretend a tool was executed. "
    "Distinguish available from unavailable capabilities and respect tool permissions."
)


class ConversationContext:
    def __init__(self, system_prompt: str = SYSTEM_PROMPT, max_messages: int = 20) -> None:
        if max_messages < 1:
            raise ValueError("max_messages must be positive")
        self.system_prompt = system_prompt
        self.max_messages = max_messages
        self._messages: list[Message] = []

    @property
    def messages(self) -> tuple[Message, ...]:
        return tuple(self._messages)

    def request(
        self,
        prompt: str,
        available_tools: tuple[dict[str, object], ...] = (),
    ) -> ChatRequest:
        self._messages.append(Message(Role.USER, prompt))
        self._trim()
        return ChatRequest(
            messages=self.messages,
            system_prompt=self.system_prompt,
            available_tools=available_tools,
        )

    def add_response(self, message: Message) -> None:
        self._messages.append(message)
        self._trim()

    def _trim(self) -> None:
        if len(self._messages) > self.max_messages:
            del self._messages[: len(self._messages) - self.max_messages]
