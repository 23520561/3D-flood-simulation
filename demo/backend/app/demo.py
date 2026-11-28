"""Backward-compatibility adapter for synthetic demo store.
Delegates to app.repositories.demo_repo.
"""
from __future__ import annotations
from app.repositories.demo_repo import (
    WIDTH,
    CELL_SIZE,
    COLS,
    ROWS,
    SCENARIOS,
    ground_at,
    get_demo_scene as demo_scene,
    get_demo_state as demo_state,
)

__all__ = [
    "WIDTH",
    "CELL_SIZE",
    "COLS",
    "ROWS",
    "SCENARIOS",
    "ground_at",
    "demo_scene",
    "demo_state",
]
