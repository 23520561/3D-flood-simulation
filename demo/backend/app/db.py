"""Backward-compatibility adapter for PostGIS database operations.
Delegates to app.core.database and app.repositories.postgis_repo.
"""
from __future__ import annotations
from app.core.database import (
    configured,
    get_connection,
)
from app.repositories.postgis_repo import (
    read_scene,
    read_scenario_steps as scenario_steps,
    read_water_state as read_state,
)

__all__ = [
    "configured",
    "get_connection",
    "read_scene",
    "scenario_steps",
    "read_state",
]
