import api from "@/services/api";
import { getHealthAlarmWebSocketUrl } from "./healthAlarmService";


const REQUEST_TIMEOUT_MS = 10000;


function positiveInteger(value, fallback) {
  const parsed = Number(value);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : fallback;
}


export async function getHealthAlarmHistory({
  page = 1,
  limit = 20,
  resourceType = "",
  status = "",
  area = "",
  signal,
} = {}) {
  const params = {
    page: positiveInteger(page, 1),
    limit: positiveInteger(limit, 20),
  };

  if (resourceType) params.resource_type = resourceType;
  if (status) params.status = status;
  if (area) params.area = area;

  const response = await api.get("/health-events/history", {
    params,
    signal,
    timeout: REQUEST_TIMEOUT_MS,
  });
  const payload = response.data ?? {};

  return {
    data: Array.isArray(payload.data) ? payload.data : [],
    page: positiveInteger(payload.page, params.page),
    limit: positiveInteger(payload.limit, params.limit),
    totalItems: Math.max(0, Number(payload.total_items) || 0),
    totalPages: Math.max(0, Number(payload.total_pages) || 0),
  };
}


export function subscribeToHealthAlarmHistoryUpdates(onUpdate) {
  let disposed = false;
  let socket = null;
  let reconnectTimer = null;
  let updateTimer = null;

  // Batch bursts of health events into one history request with current filters.
  const requestUpdate = () => {
    if (disposed || document.visibilityState === "hidden" || updateTimer !== null) return;
    updateTimer = window.setTimeout(() => {
      updateTimer = null;
      if (!disposed) onUpdate();
    }, 200);
  };

  const scheduleReconnect = () => {
    if (disposed || reconnectTimer !== null) return;
    reconnectTimer = window.setTimeout(() => {
      reconnectTimer = null;
      connect();
    }, 3000);
  };

  const connect = () => {
    if (disposed) return;
    try {
      const connection = new WebSocket(getHealthAlarmWebSocketUrl());
      socket = connection;
      connection.onopen = requestUpdate;
      connection.onmessage = ({ data }) => {
        if (disposed) return;
        try {
          const payload = JSON.parse(data);
          if (
            payload?.type === "health_alarm" &&
            (payload.action === "ACTIVE" || payload.action === "RESOLVED")
          ) {
            requestUpdate();
          }
        } catch {
          // Ignore malformed messages without disrupting history updates.
        }
      };
      connection.onerror = () => connection.close();
      connection.onclose = () => {
        if (socket === connection) socket = null;
        scheduleReconnect();
      };
    } catch {
      scheduleReconnect();
    }
  };

  const handleVisibilityChange = () => {
    if (document.visibilityState === "visible") requestUpdate();
  };

  // Periodic reconciliation also covers events missed while the socket is down.
  const pollTimer = window.setInterval(requestUpdate, 15000);
  document.addEventListener("visibilitychange", handleVisibilityChange);
  window.addEventListener("focus", requestUpdate);
  connect();

  return () => {
    disposed = true;
    window.clearInterval(pollTimer);
    if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
    if (updateTimer !== null) window.clearTimeout(updateTimer);
    document.removeEventListener("visibilitychange", handleVisibilityChange);
    window.removeEventListener("focus", requestUpdate);
    if (socket !== null) {
      socket.onopen = null;
      socket.onmessage = null;
      socket.onerror = null;
      socket.onclose = null;
      socket.close();
    }
  };
}
