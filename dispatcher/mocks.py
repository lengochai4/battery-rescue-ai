"""Robot và trạm pin giả lập.

Tin nhắn vào/ra là dict, dùng đúng tên trường trong shared/messages.py
và core/swap_station/models.py.
"""
from .models import IncidentType, RobotStatus

# Cấu hình nhóm đang là 0.5, nhưng với bản đồ 240 m thì robot chỉ đi được 200 m.
ENERGY_PER_METER = 0.1
LOW_ENERGY = 20.0


class MockRobot:
    def __init__(self, robot, graph, energy_per_meter=ENERGY_PER_METER):
        self.robot = robot
        self.graph = graph
        self.energy_per_meter = energy_per_meter
        self.mission = None
        self.index = 0
        self._failed_reason = None
        self._reported = False

    def _route_error(self, route):
        if not route or route[0] != self.robot.position:
            return "INVALID_ROUTE"
        if not all(self.graph.has_edge(a, b) for a, b in zip(route, route[1:])):
            return "INVALID_ROUTE"
        return None

    def _start(self, route):
        self.mission["route"] = list(route)
        self.index = 0
        self._reported = False
        to_station = self.mission["station_id"] in route
        self.robot.status = (RobotStatus.MOVING_TO_STATION if to_station
                             else RobotStatus.MOVING_TO_CUSTOMER)

    def assign_mission(self, msg):
        reason = self._route_error(msg["route"])
        if self.robot.status != RobotStatus.IDLE:
            reason = "ROBOT_BUSY"
        if msg["robot_id"] != self.robot.robot_id:
            reason = "WRONG_ROBOT"
        if reason:
            return {"message_type": "MISSION_REJECTED", "mission_id": msg["mission_id"],
                    "robot_id": self.robot.robot_id, "accepted": False, "reason": reason}
        self.mission = dict(msg)
        self.robot.current_mission_id = msg["mission_id"]
        self._start(msg["route"])
        return {"message_type": "MISSION_ACCEPTED", "mission_id": msg["mission_id"],
                "robot_id": self.robot.robot_id, "accepted": True}

    def receive_route_update(self, msg):
        if (not self.mission or msg["mission_id"] != self.mission["mission_id"]
                or msg["route_version"] <= self.mission["route_version"]
                or self._route_error(msg["route"])):
            return False
        self.mission["route_version"] = msg["route_version"]
        self._start(msg["route"])
        return True

    def fail(self, reason="BROKEN"):
        """Cài sự cố hỏng robot."""
        self._failed_reason = reason
        self._reported = False

    @property
    def finished(self):
        return bool(self.mission) and self.index == len(self.mission["route"]) - 1

    def report(self):
        return {"message_type": "TELEMETRY", "robot_id": self.robot.robot_id,
                "position": self.robot.position,
                "energy_level": round(self.robot.energy_level, 1),
                "status": self.robot.status.value,
                "mission_id": self.robot.current_mission_id}

    def _once(self, message):
        if self._reported:
            return []
        self._reported = True
        return [message]

    def _incident(self, kind, blocked_edge=None):
        self.robot.status = RobotStatus.BLOCKED
        return self._once({
            "message_type": "INCIDENT_REPORT",
            "mission_id": self.mission["mission_id"], "robot_id": self.robot.robot_id,
            "incident_type": kind.value, "current_node": self.robot.position,
            "blocked_edge": blocked_edge, "robot_operational": True,
            "route_version": self.mission["route_version"]})

    def tick(self):
        """Đi tối đa một cạnh, trả về danh sách sự cố mới."""
        if self._failed_reason:
            self.robot.status = RobotStatus.FAILED
            return self._once({
                "message_type": "ROBOT_FAILURE",
                "mission_id": self.robot.current_mission_id or "",
                "robot_id": self.robot.robot_id, "current_node": self.robot.position,
                "reason": self._failed_reason, "robot_operational": False})
        if not self.mission or self.finished:
            return []
        here, nxt = self.mission["route"][self.index:self.index + 2]
        if self.graph.is_blocked(here, nxt):
            return self._incident(IncidentType.ROAD_BLOCKED, [here, nxt])
        cost = self.graph.length(here, nxt) * self.energy_per_meter
        if cost > self.robot.energy_level:
            return self._incident(IncidentType.LOW_ENERGY)
        self.robot.energy_level -= cost
        self.robot.position = nxt
        self.index += 1
        if self.robot.energy_level <= LOW_ENERGY and not self.finished:
            return self._incident(IncidentType.LOW_ENERGY)
        return []


class MockSwapStation:
    def __init__(self, depots):
        self.depots = depots
        self._reservations = {}
        self._counter = 0

    def handle_battery_request(self, req):
        excluded = req.get("excluded_stations", [])
        preferred = req.get("preferred_stations", [])
        # Trạm được ưu tiên đứng trước, còn lại giữ nguyên thứ tự.
        ordered = sorted(self.depots, key=lambda d: d.station_id not in preferred)
        for depot in ordered:
            if depot.station_id in excluded:
                continue
            for battery in depot.batteries:
                if (battery.reserved_by is None
                        and battery.battery_type == req["battery_type"]
                        and battery.soc >= req.get("min_soc", 80.0)):
                    self._counter += 1
                    rid = f"RES-{self._counter:04d}"
                    battery.reserved_by = rid
                    self._reservations[rid] = (depot, battery)
                    return {"ok": True, "error_code": None, "ticket": {
                        "reservation_id": rid, "request_id": req["request_id"],
                        "robot_id": req["robot_id"], "station_id": depot.station_id,
                        "access_node": depot.access_node,
                        "battery_id": battery.battery_id,
                        "battery_type": battery.battery_type.value}}
        return {"ok": False, "ticket": None, "error_code": "NO_SUITABLE_BATTERY"}

    def release(self, reservation_id):
        entry = self._reservations.pop(reservation_id, None)
        if entry is None:
            return False
        entry[1].reserved_by = None
        return True

    def confirm_pickup(self, reservation_id):
        entry = self._reservations.pop(reservation_id, None)
        if entry is None:
            return False
        depot, battery = entry
        depot.batteries.remove(battery)
        return True
