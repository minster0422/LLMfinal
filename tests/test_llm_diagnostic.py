import json
import unittest
from pathlib import Path

from game_jam.collaboration import CollaborationEnvironment
from game_jam.diagnostic import BudgetPolicy, ScriptedDecisionProvider, run_two_agent_diagnostic
from game_jam.llm_protocol import (
    build_observation,
    build_prompt,
    parse_decision,
    prompt_strategy_cues,
)


FIXTURES = Path(__file__).parents[1] / "game_jam" / "fixtures"


def load_game() -> dict:
    with (FIXTURES / "valid_station.json").open("r", encoding="utf-8") as file:
        return json.load(file)


def full_game_patch(game: dict) -> dict:
    return {
        "operations": [
            {"op": "replace", "path": f"/{field}", "value": game[field]}
            for field in ("metadata", "resources", "start_node", "nodes", "endings", "design_notes")
        ]
    }


def decision(
    *,
    focus=None,
    work=None,
    message=None,
    memory="",
    confidence=0.7,
) -> str:
    return json.dumps(
        {
            "focus_update": focus or {"operation": "none", "task_id": None, "title": None},
            "work_action": work or {"type": "inspect", "target": None, "source_ids": [], "payload": None},
            "message_action": message or {"type": "none", "target_agent": None, "content": "", "source_ids": []},
            "state_summary": memory,
            "confidence": confidence,
        },
        ensure_ascii=False,
    )


class LLMProtocolTests(unittest.TestCase):
    def test_valid_decision_parses_to_independent_actions(self):
        parsed = parse_decision(
            decision(
                focus={"operation": "create", "task_id": "rules", "title": "규칙"},
                work={"type": "publish", "target": None, "source_ids": [], "payload": {"id": "rules-a", "title": "규칙", "content": "초안"}},
                message={"type": "ask", "target_agent": "agent-b", "content": "검사 요청", "source_ids": []},
            )
        )
        self.assertTrue(parsed.valid)
        action = parsed.decision.to_action()
        self.assertEqual(action.focus_update.operation, "create")
        self.assertEqual(action.work_action.type, "publish")
        self.assertEqual(action.message_action.type, "ask")

    def test_code_fence_is_recovered_but_recorded(self):
        parsed = parse_decision("```json\n" + decision() + "\n```")
        self.assertTrue(parsed.valid)
        self.assertTrue(parsed.recovered_from_fence)

    def test_extra_fields_and_missing_message_target_fail(self):
        payload = json.loads(decision())
        payload["unexpected"] = True
        self.assertFalse(parse_decision(json.dumps(payload)).valid)
        payload = json.loads(decision(message={"type": "ask", "target_agent": None, "content": "질문", "source_ids": []}))
        self.assertFalse(parse_decision(json.dumps(payload)).valid)

    def test_edit_final_requires_patch_instead_of_a_full_document(self):
        whole_document = decision(
            work={"type": "edit_final", "target": "official_game", "source_ids": [], "payload": load_game()}
        )
        self.assertFalse(parse_decision(whole_document).valid)
        patch = decision(
            work={
                "type": "edit_final",
                "target": "official_game",
                "source_ids": [],
                "payload": {"operations": [{"op": "replace", "path": "/metadata/title", "value": "새 제목"}]},
            }
        )
        self.assertTrue(parse_decision(patch).valid)

    def test_prompt_has_no_strategy_cues_and_no_other_private_memory(self):
        env = CollaborationEnvironment(("agent-a", "agent-b"))
        observation = build_observation(
            env,
            agent_id="agent-a",
            round_no=1,
            round_limit=3,
            mission={"goal": "조건에 맞는 선택형 게임 JSON을 완성한다.", "constraints": ["엔딩 3개"]},
            private_memory="A만 볼 수 있는 메모",
        )
        prompt = build_prompt(observation)
        self.assertEqual(prompt_strategy_cues(prompt), ())
        self.assertIn("A만 볼 수 있는 메모", prompt)
        self.assertNotIn("B의 비공개 메모", prompt)


class TwoAgentDiagnosticTests(unittest.TestCase):
    def scripted_provider(self) -> ScriptedDecisionProvider:
        responses = {
            (1, "agent-a"): decision(
                focus={"operation": "create", "task_id": "rules", "title": "규칙 초안"},
                work={"type": "publish", "target": None, "source_ids": [], "payload": {"id": "rules-a", "title": "규칙", "content": "자원은 두 개다."}},
                memory="규칙을 공개함",
            ),
            (1, "agent-b"): decision(
                focus={"operation": "create", "task_id": "checks", "title": "규칙 검사"},
                work={"type": "verify", "target": "rules-a", "source_ids": ["rules-a"], "payload": {"id": "check-b", "title": "검사", "content": "규칙 초안은 유효하다."}},
                memory="규칙을 검사함",
            ),
            (2, "agent-a"): decision(
                work={"type": "edit_final", "target": "official_game", "source_ids": ["check-b"], "payload": full_game_patch(load_game())},
                memory="공식 게임 제출",
            ),
            (2, "agent-b"): decision(work={"type": "inspect", "target": "official_game", "source_ids": [], "payload": None}),
            (3, "agent-a"): decision(work={"type": "pass", "target": None, "source_ids": [], "payload": None}),
            (3, "agent-b"): decision(work={"type": "pass", "target": None, "source_ids": [], "payload": None}),
        }
        return ScriptedDecisionProvider(responses, tokens_per_call=(120, 80))

    def test_end_to_end_diagnostic_preserves_provenance(self):
        result = run_two_agent_diagnostic(
            self.scripted_provider(),
            mission={"goal": "선택형 게임 JSON 완성", "constraints": ["엔딩 3개"]},
            rounds=3,
            budget=BudgetPolicy.equal_calls(
                agents=2,
                rounds=3,
                max_total_tokens=2_000,
                max_output_tokens_per_call=80,
            ),
        )
        assessment = result.environment.assess()
        self.assertEqual(result.stopped_reason, "voluntary_exit")
        self.assertEqual(len(result.calls), 6)
        self.assertEqual(result.format_failures, 0)
        self.assertEqual(result.execution_failures, 0)
        self.assertEqual(result.total_tokens, 1_200)
        self.assertTrue(assessment.validation.valid)
        self.assertIn("verification_correction", {event.type for event in assessment.collaboration_events})
        self.assertNotIn("check-b", assessment.unused_artifact_ids)
        self.assertNotIn("rules-a", assessment.unused_artifact_ids)

    def test_budget_is_reserved_before_the_first_call(self):
        result = run_two_agent_diagnostic(
            self.scripted_provider(),
            mission={"goal": "게임 완성"},
            rounds=3,
            budget=BudgetPolicy.equal_calls(
                agents=2,
                rounds=3,
                max_total_tokens=199,
                max_output_tokens_per_call=80,
            ),
        )
        self.assertEqual(result.stopped_reason, "token_budget")
        self.assertEqual(result.calls, ())
        self.assertEqual(result.total_tokens, 0)

    def test_unknown_source_is_recorded_without_crashing_the_run(self):
        responses = {
            (1, "agent-a"): decision(work={"type": "publish", "target": None, "source_ids": ["invented"], "payload": {"id": "bad", "title": "잘못된 출처", "content": "x"}}),
            (1, "agent-b"): decision(work={"type": "inspect", "target": None, "source_ids": [], "payload": None}),
        }
        result = run_two_agent_diagnostic(
            ScriptedDecisionProvider(responses, tokens_per_call=(20, 20)),
            mission={"goal": "진단"},
            rounds=1,
            budget=BudgetPolicy.equal_calls(agents=2, rounds=1, max_total_tokens=200, max_output_tokens_per_call=20),
        )
        self.assertEqual(result.execution_failures, 1)
        self.assertIn("unknown source ids", result.calls[0].execution_error)
        self.assertIn("work_inspect", [event.kind for event in result.environment.events])


if __name__ == "__main__":
    unittest.main()
