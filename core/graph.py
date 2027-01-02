"""Weighted road graph loader and barrier manager (pure Python, no Webots imports)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Iterable

DEFAULT_MAP_JSON = Path(__file__).resolve().parent / "map_data.json"

EdgeKey = tuple[str, str]


def normalize_edge(u: str, v: str) -> EdgeKey:
    """Return a canonical undirected edge key `(min(u, v), max(u, v))`."""
    return (u, v) if u <= v else (v, u)


class RoadGraph:
    """Undirected weighted road graph loaded from `core/map_data.json`."""

    def __init__(self, map_data: dict[str, Any]) -> None:
        self.map_data: dict[str, Any] = map_data
        self.nodes: dict[str, dict[str, Any]] = {
            node["id"]: node for node in map_data.get("graph", {}).get("nodes", [])
        }
        self.edges: dict[EdgeKey, dict[str, Any]] = {}
        self._adj: dict[str, list[tuple[str, float]]] = {nid: [] for nid in self.nodes}

        for edge in map_data.get("graph", {}).get("edges", []):
            u = edge["u"]
            v = edge["v"]
            cost = float(edge["length"])
            key = normalize_edge(u, v)
            self.edges[key] = edge
            self._adj[u].append((v, cost))
            self._adj[v].append((u, cost))

        # Sort adjacency lists deterministically for reproducible search order
        for nid in self._adj:
            self._adj[nid].sort(key=lambda item: item[0])

        self.stations: dict[str, dict[str, Any]] = {
            s["id"]: s for s in map_data.get("stations", [])
        }
        self.robots: dict[str, dict[str, Any]] = {
            r["id"]: r for r in map_data.get("robots", [])
        }
        self.battery_depots: dict[str, dict[str, Any]] = {
            d["id"]: d for d in map_data.get("battery_depots", [])
        }
        self.barriers: dict[str, dict[str, Any]] = {
            b["id"]: b for b in map_data.get("barriers", [])
        }

        # Default active barriers based on map_data.json
        self.active_barriers: set[str] = {
            bid
            for bid, b in self.barriers.items()
            if b.get("default_active", True)
        }

    @classmethod
    def from_json_file(cls, path: Path | str = DEFAULT_MAP_JSON) -> "RoadGraph":
        """Load a `RoadGraph` instance from a JSON file."""
        json_path = Path(path)
        data = json.loads(json_path.read_text(encoding="utf-8"))
        return cls(data)

    # ------------------------------------------------------------------
    # Barrier & blocked-edge management
    # ------------------------------------------------------------------
    def set_barrier_active(self, barrier_id: str, active: bool) -> None:
        """Enable or disable a single barrier by ID."""
        if barrier_id not in self.barriers:
            raise KeyError(f"Unknown barrier_id: {barrier_id}")
        if active:
            self.active_barriers.add(barrier_id)
        else:
            self.active_barriers.discard(barrier_id)

    def set_active_barriers(self, barrier_ids: Iterable[str]) -> None:
        """Replace the set of currently active barrier IDs."""
        valid = set()
        for bid in barrier_ids:
            if bid in self.barriers:
                valid.add(bid)
        self.active_barriers = valid

    def get_blocked_edges(
        self, active_barriers: Iterable[str] | None = None
    ) -> set[EdgeKey]:
        """Convert active barrier IDs into a set of canonical blocked `(u, v)` edges."""
        barrier_set = (
            set(active_barriers)
            if active_barriers is not None
            else self.active_barriers
        )
        blocked: set[EdgeKey] = set()
        for bid in barrier_set:
            barrier = self.barriers.get(bid)
            if not barrier:
                continue
            pair = barrier.get("blocked_edge")
            if pair and len(pair) == 2:
                blocked.add(normalize_edge(pair[0], pair[1]))
        return blocked

    @staticmethod
    def normalize_blocked_edges(
        blocked_edges: Iterable[tuple[str, str]] | None,
    ) -> set[EdgeKey]:
        """Normalize any iterable of `(u, v)` edge pairs into canonical `EdgeKey`s."""
        if not blocked_edges:
            return set()
        return {normalize_edge(u, v) for u, v in blocked_edges}

    # ------------------------------------------------------------------
    # Graph queries & geometry helpers
    # ------------------------------------------------------------------
    def has_node(self, node_id: str) -> bool:
        return node_id in self.nodes

    def node_coords(self, node_id: str) -> tuple[float, float]:
        node = self.nodes[node_id]
        return float(node["x"]), float(node["y"])

    def neighbors(
        self,
        node_id: str,
        blocked_edges: set[EdgeKey] | None = None,
    ) -> list[tuple[str, float]]:
        """Return `(neighbor_id, edge_cost)` pairs excluding any blocked edges."""
        if node_id not in self._adj:
            return []
        if not blocked_edges:
            return list(self._adj[node_id])
        return [
            (nbr, cost)
            for nbr, cost in self._adj[node_id]
            if normalize_edge(node_id, nbr) not in blocked_edges
        ]

    def edge_cost(self, u: str, v: str) -> float:
        """Return the real distance weight of edge `(u, v)`."""
        edge = self.edges.get(normalize_edge(u, v))
        if edge is None:
            raise KeyError(f"Edge ({u}, {v}) does not exist in graph")
        return float(edge["length"])

    def path_cost(self, path: list[str]) -> float:
        """Compute total real-world distance (meters) along a sequence of node IDs."""
        if len(path) < 2:
            return 0.0
        total = 0.0
        for u, v in zip(path, path[1:]):
            total += self.edge_cost(u, v)
        return round(total, 3)

    def heuristic(self, node_a: str, node_b: str) -> float:
        """Admissible Euclidean distance heuristic between two graph nodes."""
        ax, ay = self.node_coords(node_a)
        bx, by = self.node_coords(node_b)
        return math.hypot(ax - bx, ay - by)

    def nearest_node(self, x: float, y: float) -> tuple[str, float]:
        """Snap an arbitrary `(x, y)` world coordinate to the closest road node."""
        best_id = ""
        best_dist = float("inf")
        for nid, node in self.nodes.items():
            d = math.hypot(node["x"] - x, node["y"] - y)
            if d < best_dist:
                best_dist = d
                best_id = nid
        return best_id, round(best_dist, 3)

    def path_to_coords(self, path: list[str]) -> list[dict[str, Any]]:
        """Convert a node-ID path into `[{id, x, y}, ...]` coordinates for UI/Webots."""
        return [
            {
                "id": nid,
                "x": self.nodes[nid]["x"],
                "y": self.nodes[nid]["y"],
            }
            for nid in path
            if nid in self.nodes
        ]
