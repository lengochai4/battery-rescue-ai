"""In-memory Field Robot simulation runtime for the Flask 3D map server."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from config.settings import load_settings
from core.swap_station import BatteryType, SwapStationAgent
from field_robot import (
    EnvironmentMonitor,
    FieldRobotAgent,
    InProcessDispatcherAdapter,
    Navigator,
    RobotManager,
)
from shared.enums import EdgeState
from shared.messages import MissionAssignment
from shared.models import Robot
from simulation.city_map import CityMapData, find_shortest_path, load_map_data
from simulation.mock_dispatcher import MockDispatcher
from simulation.swap_station_bridge import RealSwapStationBridge


class WebSimulationRuntime:
    """Manages Field Robot Agents on core/map_data.json for webapp/app.py."""

    def __init__(self, map_path: str | Path = "core/map_data.json") -> None:
        self._map_path = Path(map_path)
        self._settings = load_settings()
        self.map_data: CityMapData = load_map_data(self._map_path)
        self.tick_count: int = 0
        self.customer_node: str = ""
        self.reset()

    def reset(self) -> dict[str, Any]:
        """Reset environment, barriers, 5 robots, and mock adapters."""
        self.tick_count = 0
        self.env_monitor = EnvironmentMonitor(
            graph=self.map_data.graph,
            default_traffic_factor=self._settings.environment.traffic_factor_default,
        )
        self._default_blocked: set[tuple[str, str]] = set()
        for barrier in self.map_data.barriers:
            if barrier.get("default_active", False) and len(barrier.get("blocked_edge", [])) == 2:
                u, v = barrier["blocked_edge"]
                if v in self.map_data.graph.get(u, {}):
                    self.env_monitor.set_road_blocked(u, v, barrier.get("name", "Barrier"))
                    self._default_blocked.add((u, v))

        self.manager = RobotManager()
        self.dispatcher = MockDispatcher(self.map_data.graph, robot_manager=self.manager)
        self.dispatcher.blocked_edges.update(self._default_blocked)
        self.swap_agent = SwapStationAgent.from_map_json(self._map_path)
        self.swap_bridge = RealSwapStationBridge(self.swap_agent)

        self._disp_port = InProcessDispatcherAdapter(
            on_incident=self.dispatcher.handle_incident,
            on_status=self.dispatcher.handle_status,
            on_delivery=self.dispatcher.handle_delivery,
            on_failure=self.dispatcher.handle_failure,
        )
        self._swap_port = self.swap_bridge

        for rinfo in self.map_data.robots:
            robot = Robot(
                robot_id=rinfo["id"],
                position=rinfo["start_node"],
                energy_level=200.0,
            )
            nav = Navigator(
                graph=self.map_data.graph,
                energy_cost_per_distance=self._settings.robot.movement_energy_cost_per_distance,
                low_energy_threshold=self._settings.robot.low_energy_threshold,
            )
            self.manager.register(
                FieldRobotAgent(
                    robot=robot,
                    dispatcher_port=self._disp_port,
                    swap_port=self._swap_port,
                    navigator=nav,
                    env_monitor=self.env_monitor,
                    credential_ref=self._settings.test_pickup_credential_ref,
                )
            )

        self.customer_node = next(
            (
                nid
                for nid, (_, y) in self.map_data.node_positions.items()
                if y < -30.0
                and find_shortest_path(
                    self.map_data.graph,
                    self.map_data.depots[1]["access_node"],
                    nid,
                    blocked_edges=self.dispatcher.blocked_edges,
                )
            ),
            "N_36_-32",
        )
        return self.get_state()

    def start_mission(
        self,
        robot_id: str = "ROBOT_1",
        depot_index: int = 1,
        partner_flow: bool = True,
    ) -> dict[str, Any]:
        """Reserve battery via SwapStationAgent CSP and assign mission to robot_id."""
        preferred_depot = self.map_data.depots[depot_index]
        agent = self.manager.get(robot_id)
        start_node = agent.robot.position
        mission_id = f"M-WEB-{self.tick_count + 1}"

        ok, ticket, err = self.swap_bridge.reserve_battery(
            request_id=f"REQ-{mission_id}",
            robot_id=robot_id,
            battery_type=BatteryType.LFP_48V,
            min_soc=85.0,
            preferred_stations=[preferred_depot["id"]],
        )
        if not ok or ticket is None:
            return {"accepted": False, "reason": err or "NO_SUITABLE_BATTERY"}

        station_node = ticket.access_node
        to_station = find_shortest_path(
            self.map_data.graph,
            start_node,
            station_node,
            blocked_edges=self.dispatcher.blocked_edges,
        )
        to_customer = find_shortest_path(
            self.map_data.graph,
            station_node,
            self.customer_node,
            blocked_edges=self.dispatcher.blocked_edges,
        )
        if not to_station or not to_customer:
            return {"accepted": False, "reason": "NO_REACHABLE_ROUTE"}

        mission = MissionAssignment(
            mission_id=mission_id,
            order_id=f"O-WEB-{self.tick_count + 1}",
            robot_id=robot_id,
            station_id=station_node,
            customer_node=self.customer_node,
            battery_id=ticket.battery_id,
            reservation_id=ticket.reservation_id,
            compartment_id=ticket.compartment_id,
            require_battery_return=partner_flow,
            return_route=list(reversed(to_customer)) if partner_flow else [],
            route=to_station + to_customer[1:],
            route_version=1,
        )
        self.dispatcher.register_mission_targets(mission_id, station_node, self.customer_node)
        res = self.manager.assign_mission(mission)
        return {"assignment": res, "state": self.get_state()}

    def step(self) -> dict[str, Any]:
        """Advance all registered Field Robots by one simulation tick."""
        self.tick_count += 1
        self.manager.tick_all()
        return self.get_state()

    def block_edge(self, u: str, v: str, reason: str = "Dynamic road block") -> dict[str, Any]:
        """Dynamically block an edge on the map."""
        self.env_monitor.set_road_blocked(u, v, reason)
        self.dispatcher.blocked_edges.add((u, v))
        return self.get_state()

    def get_state(self) -> dict[str, Any]:
        """Return JSON-serializable state for the 3D Three.js map."""
        robots_payload: list[dict[str, Any]] = []
        for rid in self.manager.list_robot_ids():
            r = self.manager.get(rid).robot
            x, y = self.map_data.node_positions.get(r.position, (0.0, 0.0))
            route_coords = [
                list(self.map_data.node_positions[n])
                for n in r.current_route
                if n in self.map_data.node_positions
            ]
            robots_payload.append(
                {
                    "robot_id": rid,
                    "position": r.position,
                    "x": x,
                    "y": y,
                    "status": r.status.value,
                    "energy_level": round(r.energy_level, 2),
                    "mission_id": r.current_mission_id,
                    "route_version": r.route_version,
                    "carried_battery_id": r.carried_battery_id,
                    "route": list(r.current_route),
                    "route_coords": route_coords,
                }
            )

        blocked: list[list[str]] = []
        seen: set[tuple[str, str]] = set()
        for u, neighbors in self.map_data.graph.items():
            for v in neighbors:
                pair = tuple(sorted((u, v)))
                if pair in seen:
                    continue
                seen.add(pair)
                if self.env_monitor.check_edge(u, v).state == EdgeState.BLOCKED:
                    blocked.append([u, v])

        return {
            "tick": self.tick_count,
            "customer_node": self.customer_node,
            "robots": robots_payload,
            "blocked_edges": blocked,
            "incidents_count": len(self.dispatcher.incidents),
            "deliveries_count": len(self.dispatcher.deliveries),
            "failures_count": len(self.dispatcher.failures),
            "recent_incidents": self.dispatcher.incidents[-5:],
        }
