from __future__ import annotations

import unittest

from game_jam.qwen_tool_adapter import render_tool_template
from game_jam.single_step import SINGLE_STEP_TOOLS
from game_jam.tool_prompt import build_tool_messages


class FakeTokenizer:
    def apply_chat_template(self, messages, *, tools, tokenize, add_generation_prompt):
        self.messages = messages
        self.tools = tools
        self.tokenize = tokenize
        self.add_generation_prompt = add_generation_prompt
        return "<tools>" + " ".join(tool["function"]["name"] for tool in tools) + "</tools><tool_call>"


class BrokenTokenizer(FakeTokenizer):
    def apply_chat_template(self, messages, *, tools, tokenize, add_generation_prompt):
        return "<tools>finish_turn</tools>"


class ToolTemplateTests(unittest.TestCase):
    def test_native_template_contains_every_tool(self):
        tokenizer = FakeTokenizer()
        messages = build_tool_messages({"executor_id": "agent-a"})
        rendered = render_tool_template(tokenizer, messages)
        self.assertIn("patch_game", rendered)
        self.assertFalse(tokenizer.tokenize)
        self.assertTrue(tokenizer.add_generation_prompt)

    def test_missing_tool_definition_is_rejected(self):
        with self.assertRaises(RuntimeError):
            render_tool_template(BrokenTokenizer(), build_tool_messages({}))

    def test_subset_template_uses_only_single_step_tools(self):
        tokenizer = FakeTokenizer()
        rendered = render_tool_template(tokenizer, build_tool_messages({}), SINGLE_STEP_TOOLS)
        self.assertIn("patch_game", rendered)
        self.assertNotIn("finish_turn", rendered)
        self.assertEqual(len(tokenizer.tools), 5)

    def test_prompt_does_not_assign_roles(self):
        rendered = "\n".join(message["content"] for message in build_tool_messages({}))
        self.assertNotIn("너는 기획자", rendered)
        self.assertNotIn("agent-a는", rendered)


if __name__ == "__main__":
    unittest.main()
