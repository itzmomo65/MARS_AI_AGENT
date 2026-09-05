"""Mock-only coverage for bounded, allowlisted Windows application control."""

import unittest

from mars.computer import ComputerInteraction, ComputerInteractionError, UIElement, register_computer_tools
from mars.core.agent import MARSAgent
from mars.llm.mock import MockLLMProvider
from mars.tools.builtin import create_default_registry


class FakeApprovedUi:
    def __init__(self) -> None:
        self.active = "notepad"
        self.element = UIElement("editor", "Document", "edit")
        self.actions: list[tuple[str, str]] = []

    def active_window(self): return {"application": self.active, "title": "Document"}
    def find_element(self, identifier): return self.element if identifier == "editor" else None
    def invoke(self, element, action): self.actions.append(("invoke", action)); return {"invoked": element.identifier}
    def enter_text(self, element, text): self.actions.append(("text", text)); return {"entered": len(text)}
    def activate_application(self, application): self.active = application; self.actions.append(("switch", application)); return {"active": application}


class Phase22Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.ui = FakeApprovedUi()
        self.interaction = ComputerInteraction(self.ui, max_actions=3, max_input_length=8, allowed_applications=frozenset({"notepad"}))
        self.registry = create_default_registry(computer_interaction=self.interaction)
        self.agent = MARSAgent(MockLLMProvider(), self.registry, allowed_permissions=frozenset())

    def test_mutations_stay_behind_tool_registry_confirmation(self) -> None:
        pending = self.agent.execute_tool("enter_ui_text", {"identifier": "editor", "text": "hello"})
        self.assertEqual(pending.status.value, "confirmation_required")
        self.assertEqual(self.ui.actions, [])
        approved = self.agent.execute_tool("enter_ui_text", {"identifier": "editor", "text": "hello"}, confirmation_approved=True)
        self.assertTrue(approved.success)
        self.assertEqual(self.ui.actions, [("text", "hello")])

    def test_allowlist_and_action_input_limits_are_enforced(self) -> None:
        with self.assertRaises(ComputerInteractionError):
            self.interaction.switch_application("calculator")
        self.ui.active = "calculator"
        with self.assertRaises(ComputerInteractionError):
            self.interaction.invoke("editor", "invoke")
        self.ui.active = "notepad"
        with self.assertRaises(ValueError):
            self.interaction.enter_text("editor", "too long!")
        self.assertEqual(self.registry.get("switch_approved_application").permission_level.value, "user_confirmation")


if __name__ == "__main__":
    unittest.main()
