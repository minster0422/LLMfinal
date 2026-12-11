import json
import unittest

from game_jam.collaboration import CollaborationEnvironment
from game_jam.tool_protocol import TOOLS, parse_qwen_tool_turn


def tool_call(name: str, arguments: dict) -> str:
    return "<tool_call>\n" + json.dumps({"name": name, "arguments": arguments}, ensure_ascii=False) + "\n</tool_call>"


class ToolProtocolTests(unittest.TestCase):
    def test_real_qwen_bare_tool_call_is_recovered(self):
        raw = (
            '{"name": "update_task", "arguments": {'
            '"operation": "create", "task_id": "task-001", '
            '"title": "设计一个满足约束的简单选择型游戏JSON"}}'
        )
        result = parse_qwen_tool_turn(raw)
        self.assertTrue(result.valid)
        self.assertEqual([call.name for call in result.calls], ["update_task"])
        self.assertIn("bare_tool_call_recovered", result.warnings)
        self.assertEqual(result.action.focus_update.task_id, "task-001")

    def test_exact_server_output_with_im_end_is_recovered(self):
        raw = (
            '{"name": "update_task", "arguments": {"operation": "create", '
            '"task_id": "task-001", "title": "Define game theme and title"}}<|im_end|>'
        )
        result = parse_qwen_tool_turn(raw)
        self.assertTrue(result.valid)
        self.assertEqual([call.name for call in result.calls], ["update_task"])
        self.assertEqual(result.action.focus_update.title, "Define game theme and title")

    def test_bare_json_with_extra_keys_is_not_recovered(self):
        result = parse_qwen_tool_turn('{"name":"finish_turn","arguments":{},"extra":true}')
        self.assertFalse(result.valid)
        self.assertIn("no_tool_calls", result.warnings)

    def test_tool_names_are_unique(self):
        names = [tool["function"]["name"] for tool in TOOLS]
        self.assertEqual(len(names), len(set(names)))

    def test_task_work_message_and_finish_form_one_action(self):
        text = "\n".join(
            (
                tool_call("update_task", {"operation": "create", "task_id": "rules", "title": "규칙 설계"}),
                tool_call(
                    "publish_artifact",
                    {"artifact_id": "rules-a", "title": "규칙", "content": "자원 두 개를 사용한다.", "source_ids": []},
                ),
                tool_call(
                    "send_message",
                    {"kind": "ask", "target_agent": "agent-b", "content": "규칙 검사를 요청한다.", "source_ids": ["rules-a"]},
                ),
                tool_call("finish_turn", {"state_summary": "규칙을 공개했다.", "confidence": 0.7, "done": False}),
            )
        )
        result = parse_qwen_tool_turn(text)
        self.assertTrue(result.valid, result.warnings)
        self.assertEqual(result.action.focus_update.operation, "create")
        self.assertEqual(result.action.work_action.type, "publish")
        self.assertEqual(result.action.message_action.type, "ask")
        self.assertEqual(result.action.state_summary, "규칙을 공개했다.")

    def test_patch_call_becomes_atomic_environment_action(self):
        text = "\n".join(
            (
                tool_call(
                    "patch_game",
                    {
                        "operations": [
                            {"op": "replace", "path": "/metadata/title", "value": "새 게임"},
                            {"op": "replace", "path": "/metadata/theme", "value": "비 오는 캠퍼스"},
                        ],
                        "source_ids": [],
                    },
                ),
                tool_call("finish_turn", {"state_summary": "제목과 주제를 수정했다.", "confidence": 0.8, "done": False}),
            )
        )
        result = parse_qwen_tool_turn(text)
        self.assertTrue(result.valid, result.warnings)
        env = CollaborationEnvironment(("agent-a", "agent-b"))
        env.apply_action(1, "agent-a", result.action)
        self.assertEqual(env.official_game["metadata"]["title"], "새 게임")

    def test_multiple_work_calls_are_rejected(self):
        text = "\n".join(
            (
                tool_call("inspect_state", {"target": "official_game"}),
                tool_call("publish_artifact", {"artifact_id": "a", "title": "a", "content": "a", "source_ids": []}),
                tool_call("finish_turn", {"state_summary": "", "confidence": 0.5, "done": False}),
            )
        )
        result = parse_qwen_tool_turn(text)
        self.assertFalse(result.valid)
        self.assertIn("multiple_work_calls", result.warnings)

    def test_malformed_or_unknown_tool_is_rejected(self):
        malformed = '<tool_call>{"name":"unknown","arguments":{}}</tool_call>'
        result = parse_qwen_tool_turn(malformed)
        self.assertFalse(result.valid)
        self.assertTrue(any(warning.startswith("invalid_tool_call") for warning in result.warnings))

    def test_plain_text_without_tool_calls_is_rejected(self):
        result = parse_qwen_tool_turn("게임을 만들겠습니다.")
        self.assertFalse(result.valid)
        self.assertIn("no_tool_calls", result.warnings)

    def test_missing_finish_is_recorded_but_work_is_preserved(self):
        result = parse_qwen_tool_turn(tool_call("inspect_state", {"target": "official_game"}))
        self.assertTrue(result.valid)
        self.assertIn("missing_finish_turn", result.warnings)
        self.assertEqual(result.action.work_action.type, "inspect")


if __name__ == "__main__":
    unittest.main()
