from __future__ import annotations

import json
import unittest

from game_jam.diagnostic import ProviderResponse
from run_game_jam_comparison import condition_config, fixed_role_filter
from run_game_jam_granular_pilot import run_granular_pilot


class OneOutputProvider:
    def __init__(self, output: str):
        self.output = output

    def generate(self, messages):
        return ProviderResponse(self.output, 100, 40)


class ComparisonRunnerTests(unittest.TestCase):
    def test_equal_activation_budget_changes_round_count(self):
        self.assertEqual(condition_config("solo", 20)["rounds"], 20)
        self.assertEqual(condition_config("fixed_roles", 20)["rounds"], 10)
        self.assertEqual(condition_config("free_organization", 20)["rounds"], 10)

    def test_fixed_role_filter_assigns_builder_categories(self):
        tools = [
            {"function": {"name": name}}
            for name in ("set_game_concept", "edit_scene", "edit_ending", "send_message")
        ]
        self.assertEqual(
            [tool["function"]["name"] for tool in fixed_role_filter("agent-a", tools)],
            ["set_game_concept", "edit_scene", "send_message"],
        )
        self.assertEqual(
            [tool["function"]["name"] for tool in fixed_role_filter("agent-b", tools)],
            ["edit_ending", "send_message"],
        )

    def test_unavailable_tool_call_is_rejected(self):
        output = json.dumps({
            "name": "set_game_concept",
            "arguments": {
                "title": "Hidden",
                "theme": "Should not apply",
                "estimated_minutes": 5,
                "resource_label": "Energy",
            },
        })
        result = run_granular_pilot(
            OneOutputProvider(output),
            rounds=1,
            agent_ids=("agent-a",),
            condition="test",
            tool_filter=lambda agent_id, tools: [],
        )
        self.assertEqual(result["metrics"]["invalid_step_count"], 1)
        self.assertEqual(result["metrics"]["placeholder_count"], 8)
        self.assertIn("tool_not_available:set_game_concept", result["steps"][0]["warnings"])


if __name__ == "__main__":
    unittest.main()
