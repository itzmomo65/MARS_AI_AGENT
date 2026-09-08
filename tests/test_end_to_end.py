"""Focused integration coverage for the desktop response and action paths."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from mars.config import Settings
from mars.desktop.application import create_application


class DesktopIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.settings = Settings(data_dir=root, allowed_roots=(root,), local_model="qwen3.5:9b", voice_enabled=True)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_obvious_calculation_routes_without_waiting_for_the_llm(self) -> None:
        app = create_application(self.settings)
        with patch.object(app, "_pipeline") as pipeline:
            result = app.chat("what is 25 plus 75")
        self.assertEqual(result["message"], "The answer is 100.")
        self.assertEqual(app.last_timing["route"], "calculator")
        pipeline.return_value.tts.speak.assert_called_once_with("The answer is 100.")

    def test_greeting_routes_without_waiting_for_the_llm(self) -> None:
        app = create_application(self.settings)
        with patch.object(app.agent, "chat_with_tools") as llm:
            result = app.chat("hi", speak=False)
        self.assertEqual(result["message"], "Hello. How can I help?")
        llm.assert_not_called()


    def test_calculator_and_youtube_use_fixed_controlled_targets(self) -> None:
        app = create_application(self.settings)
        with patch("mars.windows.launch.os.startfile", create=True) as launch, patch("mars.browser.visible.webbrowser.open_new_tab", return_value=True) as browser:
            calculator = app.chat("open calculator", speak=False)
            youtube = app.chat("open youtube", speak=False)
        self.assertEqual(calculator["message"], "Calculator opened.")
        launch.assert_called_once_with("calculator:")
        self.assertEqual(youtube["message"], "Opened YouTube in your default browser.")
        browser.assert_called_once_with("https://www.youtube.com")

    def test_voice_pipeline_is_reused_for_chat_and_push_to_talk(self) -> None:
        app = create_application(self.settings)
        with patch("mars.desktop.application.create_voice_pipeline") as factory:
            pipeline = factory.return_value
            app._pipeline()
            app._pipeline()
        factory.assert_called_once()
        pipeline.enable.assert_called_once()

    def test_memory_commands_use_persistent_store(self) -> None:
        app = create_application(self.settings)
        saved = app.chat("Remember that my project is called MARS.", speak=False)
        self.assertEqual(saved["message"], "I remember that.")
        found = app.chat("What do you remember about my project?", speak=False)
        self.assertIn("my project is called MARS", found["message"])
        forgotten = app.chat("Forget that my project is called MARS.", speak=False)
        self.assertEqual(forgotten["message"], "I forgot that memory.")

    def test_previous_session_reference_is_loaded_from_persistent_memory(self) -> None:
        app = create_application(self.settings)
        app.chat("Remember that we decided to use qwen3.5:9b for MARS.", speak=False)
        reference = app.chat("What did we decide about the model?", speak=False)
        self.assertIn("qwen3.5:9b", reference["message"])

    def test_capability_manifest_is_authoritative_and_registry_derived(self) -> None:
        app = create_application(self.settings)
        context = app.agent.conversation.system_prompt
        self.assertIn("AUTHORITATIVE MARS RUNTIME CAPABILITIES", context)
        self.assertIn('"launch_application"', context)
        self.assertIn('"persistent":true', context)
        self.assertIn('"microphone":"ready"', context)
        self.assertIn('"web":{"fetch":true', context)
        self.assertIn('"research":true', context)

    def test_web_search_is_a_controlled_deterministic_route(self) -> None:
        app = create_application(self.settings)
        # The route must select the registered web tool before an LLM call.
        with patch.object(app.agent, "execute_tool") as execute:
            execute.return_value.success = True
            execute.return_value.output = {"results": [{"title": "Latest AI", "url": "https://example.com"}]}
            response = app.chat("search the web for latest AI", speak=False)
        self.assertEqual(response["provider"], "mars_router")
        execute.assert_called_once()
        self.assertEqual(execute.call_args.args[0], "web_search")

    def test_current_information_uses_web_search_without_llm(self) -> None:
        app = create_application(self.settings)
        with patch.object(app.agent, "execute_tool") as execute:
            execute.return_value.success = True
            execute.return_value.output = {"results": [{"title": "AI news", "url": "https://example.com"}]}
            response = app.chat("What is the latest AI news today?", speak=False)
        self.assertEqual(response["provider"], "mars_router")
        self.assertEqual(execute.call_args.args[0], "web_search")


if __name__ == "__main__":
    unittest.main()
