"""Schema-valid starter game used as a recoverable shared workspace."""

from __future__ import annotations

from copy import deepcopy
from typing import Any


STARTER_GAME: dict[str, Any] = {
    "metadata": {
        "title": "Untitled Team Game",
        "theme": "Replace this placeholder theme",
        "estimated_minutes": 5,
    },
    "resources": [
        {"id": "energy", "label": "Energy", "initial": 0, "min": -20, "max": 20}
    ],
    "start_node": "start",
    "nodes": [
        {
            "id": "start",
            "text": "Replace this opening scene.",
            "choices": [
                {
                    "id": "start_forward",
                    "text": "Continue to the next scene",
                    "effects": {"energy": -1},
                    "next": {"type": "node", "id": "crossroads"},
                },
                {
                    "id": "start_retreat",
                    "text": "Leave early",
                    "effects": {"energy": 1},
                    "next": {"type": "ending", "id": "retreat"},
                },
            ],
        },
        {
            "id": "crossroads",
            "text": "Replace this decisive scene.",
            "choices": [
                {
                    "id": "crossroads_success",
                    "text": "Take the decisive action",
                    "effects": {"energy": -1},
                    "next": {"type": "ending", "id": "success"},
                },
                {
                    "id": "crossroads_retreat",
                    "text": "Turn back",
                    "effects": {"energy": 1},
                    "next": {"type": "ending", "id": "retreat"},
                },
            ],
        },
    ],
    "endings": [
        {"id": "success", "title": "Placeholder Success", "text": "Replace this success ending."},
        {"id": "retreat", "title": "Placeholder Retreat", "text": "Replace this retreat ending."},
    ],
    "design_notes": [
        {"constraint": "Starter template keeps the game executable.", "evidence_ids": ["start"]}
    ],
}


def new_starter_game() -> dict[str, Any]:
    return deepcopy(STARTER_GAME)


PLACEHOLDER_MARKERS = (
    "Untitled Team Game",
    "Replace this placeholder theme",
    "Replace this opening scene.",
    "Replace this decisive scene.",
    "Placeholder Success",
    "Replace this success ending.",
    "Placeholder Retreat",
    "Replace this retreat ending.",
)


def placeholder_count(game: dict[str, Any]) -> int:
    text = repr(game)
    return sum(marker in text for marker in PLACEHOLDER_MARKERS)

