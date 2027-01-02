/**
 * API client for 3D map and Field Robot simulation endpoints.
 */
export const ApiClient = {
  async fetchMap() {
    const res = await fetch("/api/map");
    if (!res.ok) throw new Error(`GET /api/map failed (${res.status})`);
    return res.json();
  },
  async fetchRobotState() {
    const res = await fetch("/api/robots/state");
    if (!res.ok) throw new Error(`GET /api/robots/state failed (${res.status})`);
    return res.json();
  },
  async startMission(robotId = "ROBOT_1", partnerFlow = true) {
    const res = await fetch("/api/robots/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ robot_id: robotId, partner_flow: partnerFlow }),
    });
    if (!res.ok) throw new Error(`POST /api/robots/start failed (${res.status})`);
    return res.json();
  },
  async stepTick() {
    const res = await fetch("/api/robots/tick", { method: "POST" });
    if (!res.ok) throw new Error(`POST /api/robots/tick failed (${res.status})`);
    return res.json();
  },
  async resetRobots() {
    const res = await fetch("/api/robots/reset", { method: "POST" });
    if (!res.ok) throw new Error(`POST /api/robots/reset failed (${res.status})`);
    return res.json();
  },
};
