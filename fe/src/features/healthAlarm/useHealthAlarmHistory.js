import { useCallback, useEffect, useRef, useState } from "react";

import {
  getHealthAlarmHistory,
  subscribeToHealthAlarmHistoryUpdates,
} from "./healthAlarmHistoryService";


const EMPTY_RESULT = {
  data: [],
  page: 1,
  limit: 20,
  totalItems: 0,
  totalPages: 0,
};


export function useHealthAlarmHistory(filters) {
  const { area, limit, page, resourceType, status } = filters;
  const requestIdRef = useRef(0);
  const [result, setResult] = useState(EMPTY_RESULT);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [refreshKey, setRefreshKey] = useState(0);

  const refresh = useCallback(() => {
    setRefreshKey((value) => value + 1);
  }, []);

  useEffect(() => {
    const requestId = requestIdRef.current + 1;
    requestIdRef.current = requestId;
    const controller = new AbortController();

    const load = async () => {
      setLoading(true);
      try {
        const nextResult = await getHealthAlarmHistory({
          area,
          limit,
          page,
          resourceType,
          status,
          signal: controller.signal,
        });
        if (requestIdRef.current !== requestId) return;
        setResult(nextResult);
        setError(null);
      } catch (requestError) {
        if (controller.signal.aborted || requestIdRef.current !== requestId) return;
        console.error("[HEALTH ALARM] History request failed:", requestError);
        setError(requestError);
      } finally {
        if (!controller.signal.aborted && requestIdRef.current === requestId) {
          setLoading(false);
        }
      }
    };

    void load();
    return () => controller.abort();
  }, [
    area,
    limit,
    page,
    resourceType,
    status,
    refreshKey,
  ]);

  useEffect(() => subscribeToHealthAlarmHistoryUpdates(refresh), [refresh]);

  return { ...result, loading, error, refresh };
}
