"""Environment monitoring for road blocks, traffic jams, accidents, and obstacles."""

from __future__ import annotations

from typing import Optional

from shared.enums import EdgeState, IncidentType
from shared.models import EdgeStatus


class EnvironmentMonitor:
    """Tracks road segment states, traffic factors, and active incidents."""

    def __init__(
        self,
        graph: dict[str, dict[str, float]],
        default_traffic_factor: float = 1.0,
        allow_road_block: bool = True,
        allow_accident: bool = True,
        allow_traffic_jam: bool = True,
    ) -> None:
        self._graph = graph
        self._default_traffic_factor = default_traffic_factor
        self._allow_road_block = allow_road_block
        self._allow_accident = allow_accident
        self._allow_traffic_jam = allow_traffic_jam
        self._edge_overrides: dict[tuple[str, str], EdgeStatus] = {}

    def _edge_exists(self, u: str, v: str) -> bool:
        return u in self._graph and v in self._graph[u]

    def _set_edge(
        self,
        u: str,
        v: str,
        state: EdgeState,
        traffic_factor: float,
        incident_type: Optional[IncidentType],
        description: Optional[str],
        bidirectional: bool = True,
    ) -> None:
        if not self._edge_exists(u, v):
            raise ValueError(f"Edge ({u}, {v}) does not exist in city graph")

        self._edge_overrides[(u, v)] = EdgeStatus(
            u=u,
            v=v,
            weight=self._graph[u][v],
            state=state,
            traffic_factor=traffic_factor,
            incident_type=incident_type,
            description=description,
        )
        if bidirectional and self._edge_exists(v, u):
            self._edge_overrides[(v, u)] = EdgeStatus(
                u=v,
                v=u,
                weight=self._graph[v][u],
                state=state,
                traffic_factor=traffic_factor,
                incident_type=incident_type,
                description=description,
            )

    def set_road_blocked(
        self, u: str, v: str, description: str = "Road segment blocked", bidirectional: bool = True
    ) -> None:
        """Mark an edge as blocked."""
        if not self._allow_road_block:
            return
        self._set_edge(
            u,
            v,
            state=EdgeState.BLOCKED,
            traffic_factor=self._default_traffic_factor,
            incident_type=IncidentType.ROAD_BLOCKED,
            description=description,
            bidirectional=bidirectional,
        )

    def set_obstacle(
        self, u: str, v: str, description: str = "Obstacle detected on road", bidirectional: bool = True
    ) -> None:
        """Mark an edge as blocked due to an obstacle."""
        self._set_edge(
            u,
            v,
            state=EdgeState.BLOCKED,
            traffic_factor=self._default_traffic_factor,
            incident_type=IncidentType.OBSTACLE,
            description=description,
            bidirectional=bidirectional,
        )

    def set_accident(
        self,
        u: str,
        v: str,
        blocking: bool = True,
        traffic_factor: float = 2.5,
        description: str = "Traffic accident on road segment",
        bidirectional: bool = True,
    ) -> None:
        """Record an accident on an edge (blocking or slowing traffic)."""
        if not self._allow_accident:
            return
        state = EdgeState.BLOCKED if blocking else EdgeState.OPEN
        self._set_edge(
            u,
            v,
            state=state,
            traffic_factor=traffic_factor,
            incident_type=IncidentType.ACCIDENT,
            description=description,
            bidirectional=bidirectional,
        )

    def set_traffic_jam(
        self,
        u: str,
        v: str,
        traffic_factor: float = 2.0,
        description: str = "Heavy traffic jam",
        bidirectional: bool = True,
    ) -> None:
        """Increase travel cost factor on an edge due to traffic jam."""
        if not self._allow_traffic_jam:
            return
        self._set_edge(
            u,
            v,
            state=EdgeState.OPEN,
            traffic_factor=max(1.0, traffic_factor),
            incident_type=IncidentType.TRAFFIC_JAM,
            description=description,
            bidirectional=bidirectional,
        )

    def clear_edge(self, u: str, v: str, bidirectional: bool = True) -> None:
        """Restore an edge to normal open state."""
        self._edge_overrides.pop((u, v), None)
        if bidirectional:
            self._edge_overrides.pop((v, u), None)

    def check_edge(self, u: str, v: str) -> EdgeStatus:
        """Return current EdgeStatus for (u, v)."""
        if not self._edge_exists(u, v):
            raise ValueError(f"Edge ({u}, {v}) does not exist in city graph")
        override = self._edge_overrides.get((u, v))
        if override is not None:
            return override
        return EdgeStatus(
            u=u,
            v=v,
            weight=self._graph[u][v],
            state=EdgeState.OPEN,
            traffic_factor=self._default_traffic_factor,
        )

    def is_edge_passable(self, u: str, v: str) -> bool:
        """Return True if edge exists and is not blocked."""
        if not self._edge_exists(u, v):
            return False
        return self.check_edge(u, v).state == EdgeState.OPEN
