from __future__ import annotations

import unittest

from game_jam.action_guard import guard_action
from game_jam.collaboration import (
    AgentAction,
    CollaborationEnvironment,
    FocusUpdate,
    MessageAction,
    WorkAction,
)


class ActionGuardTests(unittest.TestCase):
    def test_exact_agent_id_source_failure_is_dropped_and_logged(self):
        env = CollaborationEnvironment(("agent-a", "agent-b"))
        original = AgentAction(
            focus_update=FocusUpdate("create", "task-001", "theme"),
            work_action=WorkAction("inspect", target="official_game", source_ids=("agent-b",)),
        )
        guarded = guard_action(env, original, agent_id="agent-b", round_no=1)
        self.assertEqual(guarded.action.work_action.source_ids, ())
        self.assertIn("dropped_unknown_work_sources:agent-b", guarded.warnings)
        env.apply_action(1, "agent-b", guarded.action)
        self.assertIn("task-001", env.tasks)

    def test_message_can_reference_artifact_published_in_same_action(self):
        env = CollaborationEnvironment(("agent-a", "agent-b"))
        original = AgentAction(
            work_action=WorkAction(
                "publish",
                payload={"id": "artifact-1", "title": "draft", "content": "x"},
            ),
            message_action=MessageAction("broadcast", None, "published", ("artifact-1",)),
        )
        guarded = guard_action(env, original, agent_id="agent-a", round_no=1)
        self.assertEqual(guarded.action.message_action.source_ids, ("artifact-1",))
        env.apply_action(1, "agent-a", guarded.action)
        self.assertIn("artifact-1", env.artifacts)

    def test_invalid_patch_becomes_inspection_and_is_logged(self):
        env = CollaborationEnvironment(("agent-a",))
        original = AgentAction(
            work_action=WorkAction(
                "edit_final",
                target="official_game",
                payload={"operations": [{"op": "replace", "path": "/missing/x", "value": 1}]},
            )
        )
        guarded = guard_action(env, original, agent_id="agent-a", round_no=1)
        self.assertEqual(guarded.action.work_action.type, "inspect")
        self.assertTrue(any(item.startswith("invalid_patch_to_inspect:") for item in guarded.warnings))

    def test_duplicate_artifact_gets_deterministic_new_id(self):
        env = CollaborationEnvironment(("agent-a",))
        first = AgentAction(work_action=WorkAction(
            "publish", payload={"id": "a1", "title": "one", "content": "x"}
        ))
        env.apply_action(1, "agent-a", first)
        guarded = guard_action(env, first, agent_id="agent-a", round_no=2)
        self.assertEqual(guarded.action.work_action.payload["id"], "a1-agent-a-r2")


if __name__ == "__main__":
    unittest.main()
