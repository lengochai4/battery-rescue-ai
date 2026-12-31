"""Sample weighted city graph and Dijkstra (h=0 UCS) pathfinding for simulation."""

from __future__ import annotations

import heapq
from typing import Iterable, Optional

CITY_GRAPH: dict[str, dict[str, float]] = {
    "N01": {"N02": 2.0, "N04": 3.0},
    "N02": {"N01": 2.0, "N03": 2.5, "N05": 2.0},
    "N03": {"N02": 2.5, "N06": 3.0},
    "N04": {"N01": 3.0, "N05": 1.5, "N08": 2.5},
    "N05": {"N02": 2.0, "N04": 1.5, "N06": 2.0, "S01": 2.0},
    "N06": {"N03": 3.0, "N05": 2.0, "N12": 3.0},
    "N08": {"N04": 2.5, "S01": 1.5, "N09": 2.0, "N12": 3.0},
    "S01": {"N05": 2.0, "N08": 1.5, "N10": 2.0},
    "N09": {"N08": 2.0, "N10": 2.0, "N15": 2.5},
    "N10": {"S01": 2.0, "N09": 2.0, "N15": 2.5},
    "N12": {"N06": 3.0, "N08": 3.0, "N15": 2.0},
    "N15": {"N09": 2.5, "N10": 2.5, "N12": 2.0, "N20": 2.0},
    "N20": {"N15": 2.0},
}


def find_shortest_path(
    graph: dict[str, dict[str, float]],
    start: str,
    goal: str,
    blocked_edges: Optional[Iterable[tuple[str, str]]] = None,
) -> Optional[list[str]]:
    """Compute shortest path using Uniform Cost Search (A* with h=0)."""
    if start not in graph or goal not in graph:
        return None
    if start == goal:
        return [start]

    blocked = set(blocked_edges or [])
    queue: list[tuple[float, str, list[str]]] = [(0.0, start, [start])]
    best_cost: dict[str, float] = {start: 0.0}

    while queue:
        cost, node, path = heapq.heappop(queue)
        if node == goal:
            return path
        if cost > best_cost.get(node, float("inf")):
            continue
        for neighbor, weight in graph.get(node, {}).items():
            if (node, neighbor) in blocked or (neighbor, node) in blocked:
                continue
            new_cost = cost + weight
            if new_cost < best_cost.get(neighbor, float("inf")):
                best_cost[neighbor] = new_cost
                heapq.heappush(queue, (new_cost, neighbor, path + [neighbor]))

    return None
