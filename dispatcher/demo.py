"""Demo Bước 0: nạp dữ liệu, đặt pin và cho robot giả đi tới trạm.

Chạy từ thư mục gốc repo: python -m dispatcher.demo
"""
import heapq

from .loader import load_world
from .mocks import MockRobot, MockSwapStation


def _temp_route(graph, start, goal):
    """Tạm dùng cho demo. Bước sau thay bằng UCS / A* trong core/pathfinding.py."""
    queue, seen = [(0.0, start, [start])], set()
    while queue:
        cost, node, path = heapq.heappop(queue)
        if node == goal:
            return path
        if node in seen:
            continue
        seen.add(node)
        for nxt, length in graph.neighbors(node):
            heapq.heappush(queue, (cost + length, nxt, path + [nxt]))
    return None


def main():
    graph, robots, depots, orders = load_world()
    print(f"Nạp được {len(graph.coords)} nút, {len(robots)} robot, "
          f"{len(depots)} trạm pin, {len(orders)} đơn")

    order, robot = orders[0], MockRobot(robots[0], graph)
    swap = MockSwapStation(depots)
    ticket = swap.handle_battery_request({
        "request_id": order.order_id, "robot_id": robot.robot.robot_id,
        "battery_type": order.battery_type})["ticket"]
    route = _temp_route(graph, robot.robot.position, ticket["access_node"])
    if route is None:
        print("Không có đường tới trạm")
        return

    # Robot so vị trí với station_id, nên station_id là nút đường của trạm.
    reply = robot.assign_mission({
        "message_type": "MISSION_ASSIGNMENT", "mission_id": "M1",
        "order_id": order.order_id, "robot_id": robot.robot.robot_id,
        "station_id": ticket["access_node"], "customer_node": order.customer_node,
        "battery_id": ticket["battery_id"], "reservation_id": ticket["reservation_id"],
        "route": route, "route_version": 1})
    print(reply["message_type"], "-", ticket["station_id"])

    while not robot.finished:
        incidents = robot.tick()
        print(robot.report())
        if incidents:
            print("Sự cố:", incidents[0])
            break


if __name__ == "__main__":
    main()
