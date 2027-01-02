/**
 * Minimal map API client (pure map stage: `/api/map` only).
 */
export const ApiClient = {
  async fetchMap() {
    const res = await fetch("/api/map");
    if (!res.ok) {
      throw new Error(`GET /api/map failed (${res.status})`);
    }
    return res.json();
  },
};
