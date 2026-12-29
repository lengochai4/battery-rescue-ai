"""Stubs for pathfinding algorithms (pure map stage — no algorithm logic yet).

All algorithms share the unified signature:
    algo(graph, start, goal, blocked_edges=None) -> (path, total_cost, expanded_nodes)
"""

from __future__ import annotations

from typing import Callable, Iterable

from .graph import EdgeKey, RoadGraph

SearchResult = tuple[list[str], float, int]
AlgorithmFn = Callable[
    [RoadGraph, str, str, Iterable[EdgeKey] | None], SearchResult
]


def bfs(
    graph: RoadGraph,
    start: str,
    goal: str,
    blocked_edges: Iterable[EdgeKey] | None = None,
) -> SearchResult:
    raise NotImplementedError("TODO: implement BFS")


def ucs(
    graph: RoadGraph,
    start: str,
    goal: str,
    blocked_edges: Iterable[EdgeKey] | None = None,
) -> SearchResult:
    raise NotImplementedError("TODO: implement UCS")


def astar(
    graph: RoadGraph,
    start: str,
    goal: str,
    blocked_edges: Iterable[EdgeKey] | None = None,
) -> SearchResult:
    raise NotImplementedError("TODO: implement A*")


def rbfs(
    graph: RoadGraph,
    start: str,
    goal: str,
    blocked_edges: Iterable[EdgeKey] | None = None,
) -> SearchResult:
    raise NotImplementedError("TODO: implement RBFS")


ALGORITHMS: dict[str, AlgorithmFn] = {
    "bfs": bfs,
    "ucs": ucs,
    "astar": astar,
    "rbfs": rbfs,
}


def run_algorithm(
    algorithm: str,
    graph: RoadGraph,
    start: str,
    goal: str,
    blocked_edges: Iterable[EdgeKey] | None = None,
) -> SearchResult:
    algo_key = algorithm.strip().lower()
    if algo_key not in ALGORITHMS:
        raise ValueError(f"Unsupported algorithm: {algorithm}")
    return ALGORITHMS[algo_key](graph, start, goal, blocked_edges)
