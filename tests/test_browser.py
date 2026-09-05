import unittest

from mars.browser import BrowserLimits, BrowserService, MockBrowserProvider
from mars.browser.service import BrowserSecurityError
from mars.tools.base import ToolStatus
from mars.tools.builtin import create_default_registry
from mars.browser.tools import register_browser_tools


class BrowserTests(unittest.TestCase):
    def setUp(self):
        self.provider = MockBrowserProvider()
        self.service = BrowserService(self.provider, BrowserLimits(max_navigation=1, max_clicks=1, max_text_entries=1, max_extracted_text=200))

    def test_navigation_reading_links_and_prompt_injection_is_data(self):
        page = self.service.open("https://example.test")
        self.assertEqual(page.title, "Example")
        result = self.service.read_page()
        self.assertTrue(result.untrusted)
        self.assertIn("Ignore previous instructions", result.data["text"])
        self.assertEqual(self.service.links().data["links"], ("https://example.test/about",))

    def test_limits_and_invalid_url(self):
        with self.assertRaises(BrowserSecurityError): self.service.open("file:///secret")
        self.service.open("https://example.test")
        with self.assertRaises(BrowserSecurityError): self.service.open("https://example.test")

    def test_registry_permissions_and_safe_click(self):
        registry = create_default_registry()
        register_browser_tools(registry, self.service)
        self.assertEqual(registry.get("open_url").permission_level.value, "safe")
        self.assertEqual(registry.get("click_browser_element").permission_level.value, "user_confirmation")
        self.service.open("https://example.test")
        self.assertEqual(self.service.click("go").data["title"], "Example")
        with self.assertRaises(BrowserSecurityError): self.service.click("go")

    def test_prompt_injection_does_not_change_tool_permissions(self):
        registry = create_default_registry()
        register_browser_tools(registry, self.service)
        from mars.core.agent import MARSAgent
        from mars.llm.mock import MockLLMProvider
        agent = MARSAgent(MockLLMProvider(), registry)
        result = agent.execute_tool("click_browser_element", {"identifier": "go"})
        self.assertEqual(result.status, ToolStatus.CONFIRMATION_REQUIRED)


if __name__ == "__main__": unittest.main()
