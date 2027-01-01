"""Đọc đồ thị đường từ map_data.json của nhóm.

Bản tối thiểu để Dispatcher chạy độc lập. Khi gộp nhánh thì thay bằng
core.graph.RoadGraph.
"""
import math


class RoadGraph:
    def __init__(self, map_data):
        self.coords = {n["id"]: (n["x"], n["y"]) for n in map_data["graph"]["nodes"]}
        self._adj = {node: {} for node in self.coords}
        for e in map_data["graph"]["edges"]:
            self._adj[e["u"]][e["v"]] = float(e["length"])
            self._adj[e["v"]][e["u"]] = float(e["length"])
        self._blocked = set()
        for barrier in map_data.get("barriers", []):
            if barrier.get("default_active", True):
                self.block(*barrier["blocked_edge"])

    def has_node(self, node):
        return node in self.coords

    def has_edge(self, u, v):
        return v in self._adj.get(u, {})

    def length(self, u, v):
        return self._adj[u][v]

    def straight_distance(self, u, v):
        return math.dist(self.coords[u], self.coords[v])

    def neighbors(self, node):
        return [(n, d) for n, d in sorted(self._adj[node].items())
                if not self.is_blocked(node, n)]

    def block(self, u, v):
        if not self.has_edge(u, v):
            raise ValueError(f"Không có cạnh {u}-{v}")
        self._blocked.add(frozenset((u, v)))

    def unblock(self, u, v):
        self._blocked.discard(frozenset((u, v)))

    def is_blocked(self, u, v):
        return frozenset((u, v)) in self._blocked
