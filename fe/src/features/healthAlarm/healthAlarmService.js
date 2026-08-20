import api from "@/services/api";


const HEALTH_ALARM_REQUEST_TIMEOUT_MS = 5000;


export async function getActiveHealthAlarms() {
  const response = await api.get("/health-events/active", {
    timeout: HEALTH_ALARM_REQUEST_TIMEOUT_MS,
  });
  return Array.isArray(response.data?.data) ? response.data.data : [];
}


export async function getRecentHealthAlarms(limit = 200) {
  const response = await api.get("/health-events/history", {
    params: { page: 1, limit },
    timeout: HEALTH_ALARM_REQUEST_TIMEOUT_MS,
  });
  return Array.isArray(response.data?.data) ? response.data.data : [];
}


export function getHealthAlarmWebSocketUrl() {
  const httpBase = import.meta.env.VITE_API_URL || "http://localhost:6868";
  const websocketBase = httpBase.replace(/^http/i, (protocol) =>
    protocol.toLowerCase() === "https" ? "wss" : "ws"
  );
  return `${websocketBase.replace(/\/$/, "")}/health-events/ws`;
}
