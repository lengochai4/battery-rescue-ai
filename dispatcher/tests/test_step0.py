import unittest

from dispatcher.loader import load_world
from dispatcher.mocks import MockRobot, MockSwapStation
from dispatcher.models import BatteryType


class Step0Test(unittest.TestCase):
    def setUp(self):
        self.graph, robots, self.depots, self.orders = load_world()
        self.robot = MockRobot(robots[0], self.graph)
        start = self.robot.robot.position
        self.second = self.graph.neighbors(start)[0][0]
        self.route = [start, self.second]

    def mission(self, **changes):
        msg = {"mission_id": "M1", "robot_id": self.robot.robot.robot_id,
               "station_id": self.second, "route": self.route, "route_version": 1}
        msg.update(changes)
        return msg

    def test_load_sample_data(self):
        self.assertEqual((len(self.depots), len(self.orders)), (7, 5))

    def test_default_barriers_are_blocked(self):
        self.assertTrue(self.graph.is_blocked("N_-12_-24", "N_-12_-8"))

    def test_robot_moves(self):
        self.assertTrue(self.robot.assign_mission(self.mission())["accepted"])
        self.assertEqual(self.robot.tick(), [])
        self.assertTrue(self.robot.finished)
        self.assertLess(self.robot.robot.energy_level, 100)

    def test_blocked_road_is_reported_once(self):
        self.robot.assign_mission(self.mission())
        self.graph.block(*self.route)
        self.assertEqual(self.robot.tick()[0]["incident_type"], "ROAD_BLOCKED")
        self.assertEqual(self.robot.tick(), [])

    def test_route_update_needs_higher_version(self):
        self.robot.assign_mission(self.mission())
        self.assertFalse(self.robot.receive_route_update(self.mission()))
        self.assertTrue(self.robot.receive_route_update(self.mission(route_version=2)))

    def test_broken_robot(self):
        self.robot.assign_mission(self.mission())
        self.robot.fail()
        self.assertEqual(self.robot.tick()[0]["message_type"], "ROBOT_FAILURE")

    def test_reject_wrong_robot(self):
        self.assertFalse(self.robot.assign_mission(self.mission(robot_id="X"))["accepted"])

    def test_battery_is_not_reserved_twice(self):
        swap = MockSwapStation(self.depots[:1])
        req = {"request_id": "R", "robot_id": "ROBOT_1", "battery_type": BatteryType.LFP_48V}
        first = swap.handle_battery_request(req)
        self.assertTrue(first["ok"])
        self.assertFalse(swap.handle_battery_request(req)["ok"])
        swap.release(first["ticket"]["reservation_id"])
        self.assertTrue(swap.handle_battery_request(req)["ok"])


if __name__ == "__main__":
    unittest.main()
