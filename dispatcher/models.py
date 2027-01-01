"""Kiểu dữ liệu của Dispatcher.

Tên và giá trị enum khớp với shared/enums.py (nhánh field-robot) và
core/swap_station/models.py (nhánh swap-station) để sau này thay bằng bản chung.
"""
from dataclasses import dataclass
from enum import Enum
from typing import Optional


class OrderStatus(str, Enum):
    NEW = "NEW"
    VALIDATED = "VALIDATED"
    WAITING_BATTERY = "WAITING_BATTERY"
    ASSIGNED = "ASSIGNED"
    IN_PROGRESS = "IN_PROGRESS"
    INCIDENT = "INCIDENT"
    DELIVERED = "DELIVERED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


class RobotStatus(str, Enum):
    IDLE = "IDLE"
    ASSIGNED = "ASSIGNED"
    MOVING_TO_STATION = "MOVING_TO_STATION"
    MOVING_TO_CUSTOMER = "MOVING_TO_CUSTOMER"
    BLOCKED = "BLOCKED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class IncidentType(str, Enum):
    ROAD_BLOCKED = "ROAD_BLOCKED"
    TRAFFIC_JAM = "TRAFFIC_JAM"
    ACCIDENT = "ACCIDENT"
    OBSTACLE = "OBSTACLE"
    LOW_ENERGY = "LOW_ENERGY"


class BatteryType(str, Enum):
    LFP_48V = "LFP_48V"
    NMC_60V = "NMC_60V"
    NMC_72V = "NMC_72V"


@dataclass
class Order:
    order_id: str
    customer_node: str
    battery_type: BatteryType
    priority: int = 1        # số càng lớn càng ưu tiên
    created_at: int = 0      # tick tạo đơn
    status: OrderStatus = OrderStatus.NEW


@dataclass
class Robot:
    robot_id: str
    position: str
    energy_level: float = 100.0
    status: RobotStatus = RobotStatus.IDLE
    current_mission_id: Optional[str] = None


@dataclass
class Battery:
    battery_id: str
    battery_type: BatteryType
    soc: float               # % sạc
    reserved_by: Optional[str] = None


@dataclass
class Depot:
    station_id: str          # ví dụ BATTERY_DEPOT_1
    access_node: str         # nút đường để robot tới lấy pin
    batteries: list
