"""Centralized configuration loader for Field Robot Agent and simulation."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv


@dataclass(frozen=True)
class SimulationConfig:
    tick_seconds: float = 1.0
    max_steps: int = 200


@dataclass(frozen=True)
class RobotConfig:
    default_energy: float = 100.0
    low_energy_threshold: float = 20.0
    movement_energy_cost_per_distance: float = 0.5
    max_active_missions: int = 1


@dataclass(frozen=True)
class NavigationConfig:
    route_update_policy: str = "higher_version_only"
    stop_on_blocked_edge: bool = True


@dataclass(frozen=True)
class EnvironmentConfig:
    traffic_factor_default: float = 1.0
    allow_road_block_events: bool = True
    allow_accident_events: bool = True
    allow_traffic_jam_events: bool = True


@dataclass(frozen=True)
class CommunicationConfig:
    retry_count: int = 3
    retry_delay_seconds: float = 1.0


@dataclass(frozen=True)
class Settings:
    app_env: str = "development"
    log_level: str = "INFO"
    test_pickup_credential_ref: str = "TEST-CREDENTIAL-001"
    simulation: SimulationConfig = field(default_factory=SimulationConfig)
    robot: RobotConfig = field(default_factory=RobotConfig)
    navigation: NavigationConfig = field(default_factory=NavigationConfig)
    environment: EnvironmentConfig = field(default_factory=EnvironmentConfig)
    communication: CommunicationConfig = field(default_factory=CommunicationConfig)


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return data if isinstance(data, dict) else {}


def load_settings(
    config_path: str | Path | None = None,
    env_path: str | Path | None = None,
) -> Settings:
    """Load settings from .env and config/simulation.yaml."""
    base_dir = Path(__file__).resolve().parent.parent
    dotenv_file = Path(env_path) if env_path else base_dir / ".env"
    if dotenv_file.exists():
        load_dotenv(dotenv_file, override=False)

    yaml_file = Path(config_path) if config_path else base_dir / "config" / "simulation.yaml"
    raw = _read_yaml(yaml_file)

    sim_raw = raw.get("simulation", {})
    robot_raw = raw.get("robot", {})
    nav_raw = raw.get("navigation", {})
    env_raw = raw.get("environment", {})
    comm_raw = raw.get("communication", {})

    sim_cfg = SimulationConfig(
        tick_seconds=float(os.getenv("SIMULATION_TICK_SECONDS", sim_raw.get("tick_seconds", 1.0))),
        max_steps=int(sim_raw.get("max_steps", 200)),
    )
    robot_cfg = RobotConfig(
        default_energy=float(os.getenv("DEFAULT_ROBOT_ENERGY", robot_raw.get("default_energy", 100.0))),
        low_energy_threshold=float(os.getenv("LOW_ENERGY_THRESHOLD", robot_raw.get("low_energy_threshold", 20.0))),
        movement_energy_cost_per_distance=float(robot_raw.get("movement_energy_cost_per_distance", 0.5)),
        max_active_missions=int(robot_raw.get("max_active_missions", 1)),
    )
    nav_cfg = NavigationConfig(
        route_update_policy=str(nav_raw.get("route_update_policy", "higher_version_only")),
        stop_on_blocked_edge=bool(nav_raw.get("stop_on_blocked_edge", True)),
    )
    env_cfg = EnvironmentConfig(
        traffic_factor_default=float(env_raw.get("traffic_factor_default", 1.0)),
        allow_road_block_events=bool(env_raw.get("allow_road_block_events", True)),
        allow_accident_events=bool(env_raw.get("allow_accident_events", True)),
        allow_traffic_jam_events=bool(env_raw.get("allow_traffic_jam_events", True)),
    )
    comm_cfg = CommunicationConfig(
        retry_count=int(os.getenv("MAX_INCIDENT_RETRIES", comm_raw.get("retry_count", 3))),
        retry_delay_seconds=float(os.getenv("INCIDENT_RETRY_DELAY_SECONDS", comm_raw.get("retry_delay_seconds", 1.0))),
    )

    return Settings(
        app_env=os.getenv("APP_ENV", "development"),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        test_pickup_credential_ref=os.getenv("TEST_PICKUP_CREDENTIAL_REF", "TEST-CREDENTIAL-001"),
        simulation=sim_cfg,
        robot=robot_cfg,
        navigation=nav_cfg,
        environment=env_cfg,
        communication=comm_cfg,
    )
