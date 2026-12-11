"""Deterministic checks for Game Jam artifacts.

This validator deliberately avoids an LLM judge. It verifies the parts of a
choice game that can be checked objectively; creativity remains a separate
blind human/LLM evaluation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    message: str
    path: str = "$"


@dataclass(frozen=True)
class ValidationReport:
    issues: tuple[ValidationIssue, ...]
    reachable_nodes: frozenset[str]
    reachable_endings: frozenset[str]

    @property
    def valid(self) -> bool:
        return not self.issues


def _issue(issues: list[ValidationIssue], code: str, message: str, path: str = "$") -> None:
    issues.append(ValidationIssue(code=code, message=message, path=path))


def _duplicate_ids(items: Iterable[dict[str, Any]]) -> set[str]:
    seen: set[str] = set()
    duplicates: set[str] = set()
    for item in items:
        item_id = item.get("id")
        if not isinstance(item_id, str):
            continue
        if item_id in seen:
            duplicates.add(item_id)
        seen.add(item_id)
    return duplicates


def validate_game(game: dict[str, Any]) -> ValidationReport:
    issues: list[ValidationIssue] = []
    required = {"metadata", "resources", "start_node", "nodes", "endings", "design_notes"}
    missing = sorted(required - set(game))
    for key in missing:
        _issue(issues, "missing_field", f"필수 필드 '{key}'가 없습니다.", f"$.{key}")

    if missing:
        return ValidationReport(tuple(issues), frozenset(), frozenset())

    metadata = game.get("metadata")
    resources = game.get("resources")
    nodes = game.get("nodes")
    endings = game.get("endings")
    notes = game.get("design_notes")
    start_node = game.get("start_node")

    if not isinstance(metadata, dict):
        _issue(issues, "invalid_type", "metadata는 객체여야 합니다.", "$.metadata")
    else:
        for key in ("title", "theme"):
            if not isinstance(metadata.get(key), str) or not metadata[key].strip():
                _issue(issues, "invalid_metadata", f"metadata.{key}는 빈 문자열일 수 없습니다.", f"$.metadata.{key}")
        minutes = metadata.get("estimated_minutes")
        if not isinstance(minutes, int) or not 1 <= minutes <= 20:
            _issue(issues, "invalid_metadata", "예상 플레이 시간은 1~20분 정수여야 합니다.", "$.metadata.estimated_minutes")

    if not isinstance(resources, list) or not 1 <= len(resources) <= 4:
        _issue(issues, "invalid_resources", "자원은 1~4개 배열이어야 합니다.", "$.resources")
        resources = []
    if not isinstance(nodes, list) or len(nodes) < 2:
        _issue(issues, "invalid_nodes", "노드는 최소 2개여야 합니다.", "$.nodes")
        nodes = []
    if not isinstance(endings, list) or len(endings) < 2:
        _issue(issues, "invalid_endings", "엔딩은 최소 2개여야 합니다.", "$.endings")
        endings = []
    if not isinstance(notes, list) or not notes:
        _issue(issues, "invalid_design_notes", "제약 근거가 최소 1개 필요합니다.", "$.design_notes")
        notes = []

    for item_type, items in (("resource", resources), ("node", nodes), ("ending", endings)):
        for duplicate in sorted(_duplicate_ids(x for x in items if isinstance(x, dict))):
            _issue(issues, "duplicate_id", f"중복된 {item_type} id: {duplicate}")

    resource_map = {x.get("id"): x for x in resources if isinstance(x, dict) and isinstance(x.get("id"), str)}
    node_map = {x.get("id"): x for x in nodes if isinstance(x, dict) and isinstance(x.get("id"), str)}
    ending_map = {x.get("id"): x for x in endings if isinstance(x, dict) and isinstance(x.get("id"), str)}

    for resource_id, resource in resource_map.items():
        values = (resource.get("min"), resource.get("initial"), resource.get("max"))
        if not all(isinstance(value, int) for value in values):
            _issue(issues, "invalid_resource_range", f"자원 {resource_id}의 min/initial/max는 정수여야 합니다.")
        elif not values[0] <= values[1] <= values[2]:
            _issue(issues, "invalid_resource_range", f"자원 {resource_id}는 min <= initial <= max여야 합니다.")

    if not isinstance(start_node, str) or start_node not in node_map:
        _issue(issues, "invalid_start", "start_node가 존재하는 노드를 가리키지 않습니다.", "$.start_node")

    graph: dict[str, list[tuple[str, str]]] = {node_id: [] for node_id in node_map}
    all_content_ids = set(node_map) | set(ending_map)
    for node_id, node in node_map.items():
        choices = node.get("choices")
        if not isinstance(choices, list) or not choices:
            _issue(issues, "missing_choices", f"노드 {node_id}에 선택지가 없습니다.")
            continue
        choice_ids: set[str] = set()
        for index, choice in enumerate(choices):
            path = f"$.nodes[{node_id}].choices[{index}]"
            if not isinstance(choice, dict):
                _issue(issues, "invalid_choice", "선택지는 객체여야 합니다.", path)
                continue
            choice_id = choice.get("id")
            if not isinstance(choice_id, str) or not choice_id:
                _issue(issues, "invalid_choice_id", f"노드 {node_id}의 선택지 id가 잘못됐습니다.", path)
            elif choice_id in choice_ids:
                _issue(issues, "duplicate_choice_id", f"노드 {node_id}에서 선택지 id {choice_id}가 중복됩니다.", path)
            else:
                choice_ids.add(choice_id)

            effects = choice.get("effects")
            if not isinstance(effects, dict) or not effects:
                _issue(issues, "missing_effect", "모든 선택지는 자원을 하나 이상 변화시켜야 합니다.", path)
            else:
                for resource_id, delta in effects.items():
                    if resource_id not in resource_map:
                        _issue(issues, "unknown_resource", f"알 수 없는 자원 {resource_id}를 사용했습니다.", path)
                    if not isinstance(delta, int) or delta == 0:
                        _issue(issues, "invalid_effect", "자원 변화량은 0이 아닌 정수여야 합니다.", path)

            next_value = choice.get("next")
            if not isinstance(next_value, dict):
                _issue(issues, "invalid_next", "next는 type과 id를 가진 객체여야 합니다.", path)
                continue
            target_type = next_value.get("type")
            target_id = next_value.get("id")
            target_map = node_map if target_type == "node" else ending_map if target_type == "ending" else {}
            if target_type not in {"node", "ending"} or target_id not in target_map:
                _issue(issues, "broken_reference", f"{node_id}의 선택지가 존재하지 않는 목적지를 가리킵니다.", path)
            elif isinstance(target_id, str):
                graph[node_id].append((target_type, target_id))

    for index, note in enumerate(notes):
        if not isinstance(note, dict) or not isinstance(note.get("constraint"), str) or not note["constraint"].strip():
            _issue(issues, "invalid_design_note", "제약 설명은 빈 문자열일 수 없습니다.", f"$.design_notes[{index}]")
            continue
        evidence_ids = note.get("evidence_ids")
        if not isinstance(evidence_ids, list) or not evidence_ids:
            _issue(issues, "missing_evidence", "각 제약에는 근거 id가 필요합니다.", f"$.design_notes[{index}]")
            continue
        for evidence_id in evidence_ids:
            if evidence_id not in all_content_ids:
                _issue(issues, "broken_evidence", f"존재하지 않는 근거 id: {evidence_id}", f"$.design_notes[{index}]")

    reachable_nodes: set[str] = set()
    reachable_endings: set[str] = set()
    if isinstance(start_node, str) and start_node in node_map:
        pending = [start_node]
        while pending:
            current = pending.pop()
            if current in reachable_nodes:
                continue
            reachable_nodes.add(current)
            for target_type, target_id in graph.get(current, []):
                if target_type == "node" and target_id not in reachable_nodes:
                    pending.append(target_id)
                elif target_type == "ending":
                    reachable_endings.add(target_id)

    for node_id in sorted(set(node_map) - reachable_nodes):
        _issue(issues, "unreachable_node", f"시작점에서 노드 {node_id}에 도달할 수 없습니다.")
    for ending_id in sorted(set(ending_map) - reachable_endings):
        _issue(issues, "unreachable_ending", f"시작점에서 엔딩 {ending_id}에 도달할 수 없습니다.")

    memo: dict[str, bool] = {}

    def can_reach_ending(node_id: str, visiting: set[str]) -> bool:
        if node_id in memo:
            return memo[node_id]
        if node_id in visiting:
            return False
        next_visiting = visiting | {node_id}
        result = any(
            target_type == "ending" or can_reach_ending(target_id, next_visiting)
            for target_type, target_id in graph.get(node_id, [])
        )
        memo[node_id] = result
        return result

    for node_id in sorted(reachable_nodes):
        if not can_reach_ending(node_id, set()):
            _issue(issues, "nonterminating_region", f"노드 {node_id}에서 어떤 엔딩에도 도달할 수 없습니다.")

    # Explore the finite resource state space. This catches a structurally
    # reachable choice that would make the fixed renderer reject the game.
    resource_ids = tuple(sorted(resource_map))
    resource_ranges_valid = all(
        isinstance(resource_map[resource_id].get(key), int)
        for resource_id in resource_ids
        for key in ("min", "initial", "max")
    )
    if isinstance(start_node, str) and start_node in node_map and resource_ranges_valid:
        initial = tuple(resource_map[resource_id]["initial"] for resource_id in resource_ids)
        pending_states: list[tuple[str, tuple[int, ...]]] = [(start_node, initial)]
        seen_states: set[tuple[str, tuple[int, ...]]] = set()
        reported_bounds: set[tuple[str, str, str]] = set()
        state_limit = 20_000
        while pending_states and len(seen_states) < state_limit:
            node_id, values = pending_states.pop()
            state = (node_id, values)
            if state in seen_states:
                continue
            seen_states.add(state)
            current_values = dict(zip(resource_ids, values))
            for choice in node_map[node_id].get("choices", []):
                if not isinstance(choice, dict) or not isinstance(choice.get("effects"), dict):
                    continue
                next_values = dict(current_values)
                valid_effects = True
                for resource_id, delta in choice["effects"].items():
                    if resource_id not in resource_map or not isinstance(delta, int):
                        valid_effects = False
                        break
                    next_values[resource_id] += delta
                    definition = resource_map[resource_id]
                    if not definition["min"] <= next_values[resource_id] <= definition["max"]:
                        key = (node_id, str(choice.get("id")), resource_id)
                        if key not in reported_bounds:
                            _issue(
                                issues,
                                "resource_out_of_bounds",
                                f"노드 {node_id}의 선택지 {choice.get('id')}가 {resource_id}를 허용 범위 밖으로 만듭니다.",
                            )
                            reported_bounds.add(key)
                        valid_effects = False
                next_ref = choice.get("next")
                if (
                    valid_effects
                    and isinstance(next_ref, dict)
                    and next_ref.get("type") == "node"
                    and next_ref.get("id") in node_map
                ):
                    pending_states.append(
                        (next_ref["id"], tuple(next_values[resource_id] for resource_id in resource_ids))
                    )
        if pending_states:
            _issue(issues, "state_space_limit", "자원 상태 공간이 검증 한도를 초과했습니다.")

    return ValidationReport(tuple(issues), frozenset(reachable_nodes), frozenset(reachable_endings))
