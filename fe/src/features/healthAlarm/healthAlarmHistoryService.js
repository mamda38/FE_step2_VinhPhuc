import api from "@/services/api";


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
