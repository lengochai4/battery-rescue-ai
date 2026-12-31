"""RobotManager: manages multiple FieldRobotAgent instances."""

from __future__ import annotations

from typing import Any, Union

from field_robot.robot_agent import FieldRobotAgent
from shared.enums import ErrorCode, RobotStatus
from shared.messages import MissionAssignment, RouteUpdate


class RobotManager:
    """Registry and coordinator for multiple simulated field robots."""

    def __init__(self) -> None:
        self._robots: dict[str, FieldRobotAgent] = {}

    def register(self, agent: FieldRobotAgent) -> None:
        """Register a FieldRobotAgent by its robot_id."""
        rid = agent.robot.robot_id
        if rid in self._robots:
            raise ValueError(f"Robot {rid} is already registered")
        self._robots[rid] = agent

    def get(self, robot_id: str) -> FieldRobotAgent:
        """Return the FieldRobotAgent for robot_id."""
        if robot_id not in self._robots:
            raise KeyError(f"Unknown robot_id: {robot_id}")
        return self._robots[robot_id]

    def list_robot_ids(self) -> list[str]:
        return sorted(self._robots.keys())

    def assign_mission(
        self, mission_data: Union[dict[str, Any], MissionAssignment]
    ) -> dict[str, Any]:
        """Route a MissionAssignment to the target robot."""
        data = mission_data.to_dict() if isinstance(mission_data, MissionAssignment) else mission_data
        robot_id = data.get("robot_id", "")
        if robot_id not in self._robots:
            return {
                "accepted": False,
                "mission_id": data.get("mission_id", ""),
                "robot_id": robot_id,
                "reason": ErrorCode.WRONG_ROBOT.value,
            }
        return self._robots[robot_id].assign_mission(data)

    def receive_route_update(
        self, update_data: Union[dict[str, Any], RouteUpdate]
    ) -> dict[str, Any]:
        """Forward a RouteUpdate to the target robot."""
        data = update_data.to_dict() if isinstance(update_data, RouteUpdate) else update_data
        robot_id = data.get("robot_id", "")
        if robot_id not in self._robots:
            return {
                "accepted": False,
                "mission_id": data.get("mission_id", ""),
                "robot_id": robot_id,
                "reason": ErrorCode.WRONG_ROBOT.value,
            }
        return self._robots[robot_id].receive_route_update(data)

    def tick_all(self) -> dict[str, RobotStatus]:
        """Advance all registered robots by one tick."""
        return {rid: agent.tick() for rid, agent in self._robots.items()}

    def get_fleet_status(self) -> dict[str, dict[str, Any]]:
        """Return a summary dictionary of all robots' current states."""
        return {
            rid: {
                "position": agent.robot.position,
                "energy_level": agent.robot.energy_level,
                "status": agent.robot.status.value,
                "mission_id": agent.robot.current_mission_id,
                "route_version": agent.robot.route_version,
                "carried_battery_id": agent.robot.carried_battery_id,
            }
            for rid, agent in self._robots.items()
        }
