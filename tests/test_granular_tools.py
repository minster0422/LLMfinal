from __future__ import annotations

import json
import unittest

from game_jam.action_guard import guard_action
from game_jam.collaboration import CollaborationEnvironment
from game_jam.granular_tools import granular_call_to_action, parse_granular_call
from game_jam.starter_game import new_starter_game, placeholder_count
from game_jam.validator import validate_game


class GranularToolTests(unittest.TestCase):
    def test_starter_game_is_schema_valid(self):
        game = new_starter_game()
        self.assertTrue(validate_game(game).valid)
        self.assertEqual(placeholder_count(game), 8)

    def test_concept_call_is_small_and_keeps_game_valid(self):
        raw = json.dumps({
            "name": "set_game_concept",
            "arguments": {
                "title": "Signal Garden",
                "theme": "Restoring a forgotten orbital garden",
                "estimated_minutes": 6,
                "resource_label": "Oxygen",
                "source_ids": [],
            },
        }) + "<|im_end|>"
        parsed = parse_granular_call(raw)
        self.assertTrue(parsed.valid)
        env = CollaborationEnvironment(("agent-a",), initial_game=new_starter_game())
        action = granular_call_to_action(parsed.call, env, agent_id="agent-a", round_no=1)
        guarded = guard_action(env, action, agent_id="agent-a", round_no=1)
        env.apply_action(1, "agent-a", guarded.action)
        self.assertTrue(validate_game(env.official_game).valid)
        self.assertEqual(env.official_game["metadata"]["title"], "Signal Garden")
        self.assertEqual(placeholder_count(env.official_game), 6)

    def test_scene_call_replaces_only_one_scene(self):
        raw = '<tool_call>' + json.dumps({
            "name": "edit_scene",
            "arguments": {
                "scene_id": "start",
                "text": "The garden wakes as its oxygen alarms begin to pulse.",
                "primary_choice_text": "Enter the control greenhouse",
                "primary_energy_delta": -1,
                "retreat_choice_text": "Seal the hatch and leave",
                "retreat_energy_delta": 0,
                "source_ids": [],
            },
        }) + '</tool_call>'
        parsed = parse_granular_call(raw)
        self.assertTrue(parsed.valid)
        env = CollaborationEnvironment(("agent-a",), initial_game=new_starter_game())
        action = granular_call_to_action(parsed.call, env, agent_id="agent-a", round_no=1)
        env.apply_action(1, "agent-a", action)
        self.assertTrue(validate_game(env.official_game).valid)
        self.assertEqual(env.official_game["nodes"][1]["text"], "Replace this decisive scene.")

    def test_removed_large_patch_tool_is_rejected(self):
        raw = json.dumps({"name": "patch_game", "arguments": {"operations": [], "source_ids": []}})
        parsed = parse_granular_call(raw)
        self.assertFalse(parsed.valid)
        self.assertTrue(any("invalid_tool_call" in warning for warning in parsed.warnings))


if __name__ == "__main__":
    unittest.main()

