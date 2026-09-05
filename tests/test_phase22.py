"""Mock-only coverage for bounded, allowlisted Windows application control."""

import unittest
from unittest.mock import patch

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
        self.agent = MARSAgent(MockLLMProvider(), self.registry)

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

    def test_discovery_inspection_and_adapter_time_limit_are_bounded(self) -> None:
        apps = self.agent.execute_tool("list_approved_applications", {})
        self.assertEqual(apps.output, {"applications": ["notepad"]})
        element = self.agent.execute_tool("inspect_ui_element", {"identifier": "editor"})
        self.assertTrue(element.success)
        self.assertEqual(element.output["control_type"], "edit")
        interaction = ComputerInteraction(self.ui, max_action_seconds=0.1, allowed_applications=frozenset({"notepad"}))
        with patch("mars.computer.adapters.monotonic", side_effect=(0.0, 1.0)):
            with self.assertRaises(ComputerInteractionError):
                interaction.invoke("editor", "invoke")


if __name__ == "__main__":
    unittest.main()
