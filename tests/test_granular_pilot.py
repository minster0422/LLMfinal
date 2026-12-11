from __future__ import annotations

import json
import unittest

from game_jam.diagnostic import ProviderResponse
from game_jam.collaboration import CollaborationEnvironment
from game_jam.starter_game import new_starter_game
from run_game_jam_granular_pilot import available_tools, run_granular_pilot


class SequenceProvider:
    def __init__(self, outputs):
        self.outputs = iter(outputs)

    def generate(self, messages):
        return ProviderResponse(next(self.outputs), 100, 60)


def call(name, **arguments):
    return json.dumps({"name": name, "arguments": arguments}, ensure_ascii=False)


class GranularPilotTests(unittest.TestCase):
    def test_completed_builder_categories_are_removed_from_available_tools(self):
        env = CollaborationEnvironment(("agent-a",), initial_game=new_starter_game())
        initial = {tool["function"]["name"] for tool in available_tools(env)}
        self.assertIn("set_game_concept", initial)
        self.assertIn("edit_scene", initial)
        self.assertIn("edit_ending", initial)
        env.official_game["metadata"]["title"] = "Signal Garden"
        env.official_game["metadata"]["theme"] = "Orbital restoration"
        updated = {tool["function"]["name"] for tool in available_tools(env)}
        self.assertNotIn("set_game_concept", updated)
        self.assertIn("edit_scene", updated)
    def test_five_small_edits_reach_goal_and_stop_early(self):
        outputs = [
            call(
                "set_game_concept", title="Signal Garden", theme="Repairing an orbital garden",
                estimated_minutes=6, resource_label="Oxygen", source_ids=[],
            ),
            call(
                "edit_scene", scene_id="start", text="Oxygen alarms wake the abandoned garden.",
                primary_choice_text="Enter the greenhouse", primary_energy_delta=-1,
                retreat_choice_text="Abandon the station", retreat_energy_delta=0, source_ids=[],
            ),
            call(
                "edit_scene", scene_id="crossroads", text="The central seed vault is losing pressure.",
                primary_choice_text="Reconnect the life-support roots", primary_energy_delta=-2,
                retreat_choice_text="Save your remaining oxygen", retreat_energy_delta=0, source_ids=[],
            ),
            call(
                "edit_ending", ending_id="success", title="Garden Reborn",
                text="The roots awaken and the station blooms again.", source_ids=[],
            ),
            call(
                "edit_ending", ending_id="retreat", title="Silent Orbit",
                text="You escape while the garden fades behind you.", source_ids=[],
            ),
            call(
                "publish_artifact", artifact_id="theme-note", title="Theme check",
                content="Keep every scene focused on oxygen and restoration.", source_ids=[],
            ),
            call(
                "send_message", kind="broadcast", target_agent=None,
                content="Use theme-note when checking consistency.", source_ids=["theme-note"],
            ),
            call(
                "add_design_note", constraint="Scenes share the oxygen-restoration theme.",
                source_ids=["theme-note"],
            ),
        ]
        result = run_granular_pilot(SequenceProvider(outputs), rounds=4, seed=1)
        self.assertIsNone(result["run"]["stopped_reason"])
        self.assertEqual(result["metrics"]["attempted_steps"], 5)
        self.assertEqual(result["metrics"]["invalid_step_count"], 0)
        self.assertTrue(result["metrics"]["official_game_valid"], result["validation"])
        self.assertEqual(result["metrics"]["placeholder_count"], 0)
        self.assertEqual(result["run"]["completion_reason"], "goal_reached:round=3:agent=agent-a")
        self.assertEqual(result["metrics"]["artifact_count"], 0)
        self.assertEqual(result["metrics"]["message_count"], 0)

    def test_all_invalid_outputs_still_preserve_playable_game(self):
        result = run_granular_pilot(
            SequenceProvider(["plain text", "also plain text"]), rounds=1, seed=1
        )
        self.assertEqual(result["metrics"]["invalid_step_count"], 2)
        self.assertTrue(result["metrics"]["official_game_valid"])
        self.assertEqual(result["metrics"]["placeholder_count"], 8)


if __name__ == "__main__":
    unittest.main()

