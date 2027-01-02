"""Sample weighted city graph and Dijkstra (h=0 UCS) pathfinding for simulation."""

from __future__ import annotations

import heapq
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Optional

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


@dataclass
class CityMapData:
    """Structured map data loaded from core/map_data.json."""

    graph: dict[str, dict[str, float]]
    node_positions: dict[str, tuple[float, float]]
    depots: list[dict[str, Any]]
    robots: list[dict[str, Any]]
    barriers: list[dict[str, Any]]
    bounds: dict[str, float]
    river: dict[str, Any] = field(default_factory=dict)
    bridges: list[dict[str, Any]] = field(default_factory=list)
    parks: list[dict[str, Any]] = field(default_factory=list)
    roto_hq: dict[str, Any] = field(default_factory=dict)


def load_map_data(map_path: str | Path = "core/map_data.json") -> CityMapData:
    """Load real city graph, depots, robots, barriers, and landmarks from map_data.json."""
    path = Path(map_path)
    raw = json.loads(path.read_text(encoding="utf-8"))

    node_positions: dict[str, tuple[float, float]] = {}
    graph: dict[str, dict[str, float]] = {}

    for node in raw.get("graph", {}).get("nodes", []):
        nid = str(node["id"])
        node_positions[nid] = (float(node["x"]), float(node["y"]))
        graph[nid] = {}

    for edge in raw.get("graph", {}).get("edges", []):
        u = str(edge["u"])
        v = str(edge["v"])
        length = float(edge["length"])
        if u in graph and v in graph:
            graph[u][v] = length
            graph[v][u] = length

    bounds = raw.get("world", {}).get(
        "bounds", {"min_x": -120.0, "max_x": 120.0, "min_y": -120.0, "max_y": 120.0}
    )

    return CityMapData(
        graph=graph,
        node_positions=node_positions,
        depots=list(raw.get("battery_depots", [])),
        robots=list(raw.get("robots", [])),
        barriers=list(raw.get("barriers", [])),
        bounds={k: float(v) for k, v in bounds.items()},
        river=dict(raw.get("river", {})),
        bridges=list(raw.get("bridges", [])),
        parks=list(raw.get("parks", [])),
        roto_hq=dict(raw.get("roto_hq", {})),
    )
