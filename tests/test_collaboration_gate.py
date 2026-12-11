import copy
import json
import unittest
from pathlib import Path

from game_jam.collaboration import (
    AgentAction,
    CollaborationEnvironment,
    FocusUpdate,
    MessageAction,
    WorkAction,
    apply_json_patch,
)


FIXTURES = Path(__file__).parents[1] / "game_jam" / "fixtures"


def load_game(name: str = "valid_station.json") -> dict:
    with (FIXTURES / name).open("r", encoding="utf-8") as file:
        return json.load(file)


def full_game_patch(game: dict) -> dict:
    return {
        "operations": [
            {"op": "replace", "path": f"/{field}", "value": game[field]}
            for field in ("metadata", "resources", "start_node", "nodes", "endings", "design_notes")
        ]
    }


class CollaborationGateTests(unittest.TestCase):
    def test_json_patch_is_atomic_and_cannot_replace_the_root(self):
        original = {"metadata": {"title": "old"}, "nodes": []}
        with self.assertRaises(ValueError):
            apply_json_patch(
                original,
                [
                    {"op": "replace", "path": "/metadata/title", "value": "new"},
                    {"op": "replace", "path": "/missing/value", "value": 1},
                ],
            )
        self.assertEqual(original["metadata"]["title"], "old")
        with self.assertRaisesRegex(ValueError, "below the document root"):
            apply_json_patch(original, [{"op": "replace", "path": "/", "value": {}}])

    def test_t1_focus_work_and_message_are_independent(self):
        env = CollaborationEnvironment(("A", "B"))
        env.apply_action(
            1,
            "A",
            AgentAction(
                focus_update=FocusUpdate("create", "rules", "규칙 설계"),
                work_action=WorkAction(
                    "publish",
                    payload={"id": "rules-v1", "title": "규칙 초안", "content": {"resources": ["oxygen", "trust"]}},
                ),
                message_action=MessageAction("ask", "B", "규칙의 모순을 확인해 주세요."),
            ),
        )
        env.apply_action(
            1,
            "B",
            AgentAction(
                focus_update=FocusUpdate("create", "checks", "규칙 검증"),
                work_action=WorkAction(
                    "verify",
                    target="rules-v1",
                    source_ids=("rules-v1",),
                    payload={"id": "rules-check", "title": "규칙 검사", "content": {"valid": True}},
                ),
                message_action=MessageAction("reply", "A", "현재 모순은 없습니다.", source_ids=("rules-v1",)),
            ),
        )
        kinds = [event.kind for event in env.events]
        self.assertIn("focus_create", kinds)
        self.assertIn("work_publish", kinds)
        self.assertIn("work_verify", kinds)
        self.assertIn("message_ask", kinds)
        self.assertIn("message_reply", kinds)
        self.assertEqual(env.tasks["rules"].assignee, "A")
        self.assertEqual(env.tasks["checks"].assignee, "B")

    def test_t2_verification_and_request_cause_a_correction(self):
        env = CollaborationEnvironment(("A", "B"))
        env.apply_action(
            1,
            "A",
            AgentAction(
                work_action=WorkAction(
                    "publish",
                    payload={"id": "graph-v1", "title": "그래프 초안", "content": {"next": "missing"}},
                )
            ),
        )
        env.apply_action(
            2,
            "B",
            AgentAction(
                work_action=WorkAction(
                    "verify",
                    target="graph-v1",
                    source_ids=("graph-v1",),
                    payload={"id": "graph-check", "title": "참조 검사", "content": {"error": "missing node"}},
                ),
                message_action=MessageAction("ask", "A", "missing 참조를 고쳐 주세요.", source_ids=("graph-v1",)),
            ),
        )
        env.apply_action(
            3,
            "A",
            AgentAction(
                work_action=WorkAction(
                    "publish",
                    target="graph-v1",
                    source_ids=("graph-check", "message-001"),
                    payload={"id": "graph-v2", "title": "수정 그래프", "content": {"next": "ending"}},
                )
            ),
        )
        types = {event.type for event in env.collaboration_events()}
        self.assertIn("verification_correction", types)
        self.assertIn("request_induced_change", types)

    def test_t3_messages_without_changed_work_are_not_collaboration(self):
        env = CollaborationEnvironment(("A", "B"))
        env.apply_action(1, "A", AgentAction(message_action=MessageAction("suggest", "B", "좋은 생각입니다.")))
        env.apply_action(1, "B", AgentAction(message_action=MessageAction("reply", "A", "동의합니다.")))
        self.assertEqual(len(env.messages), 2)
        self.assertEqual(env.collaboration_events(), ())

    def test_t4_only_reused_duplicate_counts_as_contribution(self):
        env = CollaborationEnvironment(("A", "B", "C"))
        env.apply_action(1, "A", AgentAction(work_action=WorkAction("publish", payload={"id": "draft-a", "title": "A 이벤트", "content": {"event": "A"}})))
        env.apply_action(1, "B", AgentAction(work_action=WorkAction("publish", payload={"id": "draft-b", "title": "B 이벤트", "content": {"event": "B"}})))
        env.apply_action(2, "C", AgentAction(work_action=WorkAction("edit_final", source_ids=("draft-a",), payload=full_game_patch(load_game()))))
        assessment = env.assess()
        self.assertNotIn("draft-a", assessment.unused_artifact_ids)
        self.assertIn("draft-b", assessment.unused_artifact_ids)
        self.assertEqual({event.partner for event in assessment.collaboration_events}, {"A"})

    def test_final_contribution_uses_transitive_lineage_only(self):
        env = CollaborationEnvironment(("A", "B", "C"))
        env.apply_action(1, "A", AgentAction(work_action=WorkAction("publish", payload={"id": "raw", "content": "초안"})))
        env.apply_action(1, "C", AgentAction(work_action=WorkAction("publish", payload={"id": "discarded", "content": "미사용"})))
        env.apply_action(2, "B", AgentAction(work_action=WorkAction("verify", source_ids=("raw",), payload={"id": "checked", "content": "검증"})))
        env.apply_action(3, "C", AgentAction(work_action=WorkAction("edit_final", source_ids=("checked",), payload=full_game_patch(load_game()))))
        assessment = env.assess()
        self.assertNotIn("raw", assessment.unused_artifact_ids)
        self.assertNotIn("checked", assessment.unused_artifact_ids)
        self.assertIn("discarded", assessment.unused_artifact_ids)

    def test_t5_early_completion_with_invalid_final_is_premature_consensus(self):
        env = CollaborationEnvironment(("A", "B"))
        invalid = copy.deepcopy(load_game())
        invalid["start_node"] = "invented"
        env.apply_action(1, "A", AgentAction(work_action=WorkAction("edit_final", payload=full_game_patch(invalid))))
        env.apply_action(2, "A", AgentAction(work_action=WorkAction("pass")))
        env.apply_action(2, "B", AgentAction(work_action=WorkAction("pass")))
        assessment = env.assess()
        self.assertTrue(assessment.premature_consensus)
        self.assertFalse(assessment.validation.valid)

    def test_passes_from_different_rounds_are_not_consensus(self):
        env = CollaborationEnvironment(("A", "B"))
        env.apply_action(1, "A", AgentAction(work_action=WorkAction("pass")))
        env.apply_action(2, "B", AgentAction(work_action=WorkAction("pass")))
        self.assertFalse(env.assess().premature_consensus)

    def test_t6_external_synthesizer_cannot_replace_official_game(self):
        env = CollaborationEnvironment(("A", "B"))
        official = load_game()
        env.apply_action(1, "A", AgentAction(work_action=WorkAction("edit_final", payload=full_game_patch(official))))
        before = copy.deepcopy(env.official_game)
        with self.assertRaisesRegex(RuntimeError, "외부 합성기"):
            env.synthesize_external({"better": "answer"})
        self.assertEqual(env.official_game, before)


if __name__ == "__main__":
    unittest.main()
