// fe/src/hooks/MapDashboard/useCameraState.js
import { useState, useEffect, useCallback } from 'react';
import { getCameraStatusUrl, resolveAIApiGroup } from '@/services/mapService';

const LOG_PREFIX = '[useCameraState]';

const normalizeFromICS = (data) => {
  const result = {};
  (data || []).forEach((cam) => {
    const idx = cam.cameraId;
    if (idx == null) return;
    result[idx] = {
      online: cam.status === 'Connected' && cam.enable === true,
      last_seen: cam.updated_at ?? null,
      raw: cam,
    };
  });
  return result;
};

/**
 * Hook lấy trạng thái camera.
 * URL theo nhóm area — cấu hình trong mapService.js → CAMERA_STATUS_API.getStatus
 * Area không có URL cấu hình: trả về state rỗng (không gọi API)
 */
export function useCameraState(areaId = null) {
  const [cameraState, setCameraState] = useState({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [refetchKey, setRefetchKey] = useState(0);

  const statusUrl = getCameraStatusUrl(areaId);

  const refetch = useCallback(() => setRefetchKey((k) => k + 1), []);

  const optimisticUpdate = useCallback((cameraId, updates) => {
    setCameraState((prev) => {
      const key = Number(cameraId);
      const existing = prev[key] ?? {};
      const newRaw = { ...(existing.raw ?? {}), ...updates };
      return {
        ...prev,
        [key]: {
          ...existing,
          online: newRaw.status === 'Connected' && newRaw.enable === true,
          raw: newRaw,
        },
      };
    });
  }, []);

  useEffect(() => {
    const apiGroup = resolveAIApiGroup(areaId);
    console.log(`${LOG_PREFIX} areaId=${areaId}, apiGroup=${apiGroup ?? 'null'}, statusUrl=${statusUrl ?? '(empty — không gọi API)'}`);

    if (!statusUrl) {
      console.warn(
        `${LOG_PREFIX} Bỏ qua fetch — chưa cấu hình URL trong mapService.js → CAMERA_STATUS_API.getStatus.${apiGroup ?? '?'}`
      );
      setCameraState({});
      setLoading(false);
      setError(null);
      return;
    }

    let cancelled = false;
    setLoading(true);
    setError(null);

    const fetchStatus = async () => {
      const startedAt = Date.now();
      console.log(`${LOG_PREFIX} → GET ${statusUrl}`);

      try {
        const res = await fetch(statusUrl, {
          signal: AbortSignal.timeout(8000),
        });
        console.log(`${LOG_PREFIX} ← HTTP ${res.status} (${Date.now() - startedAt}ms)`);

        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const json = await res.json();
        if (cancelled) return;

        console.log(`${LOG_PREFIX} Response:`, {
          code: json?.code,
          desc: json?.desc,
          dataLength: Array.isArray(json?.data) ? json.data.length : 'not array',
          sample: Array.isArray(json?.data) ? json.data[0] : json?.data,
        });

        if (json.code === 1000 && Array.isArray(json.data)) {
          const normalized = normalizeFromICS(json.data);
          const onlineCount = Object.values(normalized).filter((c) => c.online).length;
          console.log(
            `${LOG_PREFIX} ✅ Parsed ${Object.keys(normalized).length} camera(s), online=${onlineCount}`,
            normalized
          );
          setCameraState(normalized);
        } else {
          console.warn(
            `${LOG_PREFIX} ⚠️ Response không hợp lệ — cần code=1000 và data là mảng. Nhận:`,
            { code: json?.code, dataType: typeof json?.data }
          );
        }
        setLoading(false);
      } catch (err) {
        if (!cancelled) {
          console.error(`${LOG_PREFIX} ❌ fetch error (${Date.now() - startedAt}ms):`, err);
          setError(err.message || 'Lỗi kết nối camera status');
          setLoading(false);
        }
      }
    };

    fetchStatus();
    return () => { cancelled = true; };
  }, [areaId, statusUrl, refetchKey]);

  return { cameraState, loading, error, refetch, optimisticUpdate };
}
