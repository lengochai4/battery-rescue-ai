"""Skeleton mission dispatcher (pure map stage — no dispatch logic yet)."""

from __future__ import annotations

from typing import Any, Iterable

from .graph import RoadGraph


class MissionDispatcher:
    """Placeholder dispatcher to be implemented after map design is finalized."""

    def __init__(self, graph: RoadGraph) -> None:
        self.graph = graph

    def plan_mission(
        self,
        *,
        algorithm: str = "astar",
        goal_node: str | None = None,
        goal_x: float | None = None,
        goal_y: float | None = None,
        active_barriers: Iterable[str] | None = None,
    ) -> dict[str, Any]:
        raise NotImplementedError("TODO: implement mission dispatcher")
