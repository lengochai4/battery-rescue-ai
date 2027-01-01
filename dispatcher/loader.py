"""Nạp bản đồ, robot, trạm pin và đơn hàng mẫu."""
import json
from pathlib import Path

from .graph import RoadGraph
from .models import Battery, BatteryType, Depot, Order, Robot

DATA_DIR = Path(__file__).parent / "data"


def _read(name):
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def load_world():
    """Trả về (graph, robots, depots, orders)."""
    map_data = _read("map_data.json")
    stock = _read("depot_stock.json")
    graph = RoadGraph(map_data)
    robots = [Robot(r["id"], r["start_node"]) for r in map_data["robots"]]
    depots = [
        Depot(d["id"], d["access_node"],
              [Battery(b["id"], BatteryType(b["type"]), b["soc"])
               for b in stock.get(d["id"], [])])
        for d in map_data["battery_depots"]]
    orders = [Order(o["order_id"], o["customer_node"], BatteryType(o["battery_type"]),
                    o["priority"], o["created_at"]) for o in _read("orders.json")]
    for node in ([r.position for r in robots] + [d.access_node for d in depots]
                 + [o.customer_node for o in orders]):
        if not graph.has_node(node):
            raise ValueError(f"Nút {node} không có trên bản đồ")
    return graph, robots, depots, orders
