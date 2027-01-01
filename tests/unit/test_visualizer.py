"""Unit tests for SimulationRecorder 2D map HTML export."""

from pathlib import Path

from field_robot.communication import InProcessDispatcherAdapter, InProcessSwapAdapter
from field_robot.environment_monitor import EnvironmentMonitor
from field_robot.navigation import Navigator
from field_robot.robot_agent import FieldRobotAgent
from field_robot.robot_manager import RobotManager
from shared.models import Robot
from simulation.city_map import CITY_GRAPH
from simulation.visualizer import SimulationRecorder


def test_simulation_recorder_exports_html(tmp_path: Path) -> None:
    env = EnvironmentMonitor(CITY_GRAPH)
    env.set_road_blocked("N10", "N15")
    manager = RobotManager()
    disp = InProcessDispatcherAdapter()
    swap = InProcessSwapAdapter(lambda req: {"success": True, **req})
    agent = FieldRobotAgent(
        robot=Robot(robot_id="R01", position="N01"),
        dispatcher_port=disp,
        swap_port=swap,
        navigator=Navigator(CITY_GRAPH),
        env_monitor=env,
    )
    manager.register(agent)

    recorder = SimulationRecorder(CITY_GRAPH)
    snap = recorder.record_tick(
        tick=1,
        manager=manager,
        env_monitor=env,
        events=["Road blocked on (N10, N15)"],
        incidents_count=1,
    )

    assert snap.tick == 1
    assert ["N10", "N15"] in snap.blocked_edges or ["N15", "N10"] in snap.blocked_edges

    out_file = recorder.export_html(tmp_path / "map.html")
    assert out_file.exists()
    content = out_file.read_text(encoding="utf-8")
    assert "Battery Rescue AI" in content
    assert "R01" in content
    assert "N10" in content
