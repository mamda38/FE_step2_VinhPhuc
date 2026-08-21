import { useCallback, useEffect, useRef, useState } from "react";

import {
  getActiveHealthAlarms,
  getHealthAlarmWebSocketUrl,
  getRecentHealthAlarms,
} from "./healthAlarmService";
import {
  getEpisodeDisconnectEventIds,
  getHealthAlarmUserKey,
  loadHealthAlarmReadState,
  saveHealthAlarmReadState,
} from "./healthAlarmStorage";


const RECONNECT_DELAY_MS = 3000;


function episodeIdentity(episode) {
  return String(
    episode?._id ??
      `${episode?.resource_key ?? "resource"}:${episode?.disconnect_event_id ?? "event"}`
  );
}


function eventTime(episode) {
  const value = episode?.updated_at ?? episode?.started_at ?? episode?.source_timestamp;
  const parsed = typeof value === "number" ? value * 1000 : Date.parse(value);
  return Number.isFinite(parsed) ? parsed : 0;
}


function sortEpisodes(episodes) {
  return [...episodes].sort((left, right) => {
    const activeDifference = Number(right?.status === "ACTIVE") - Number(left?.status === "ACTIVE");
    return activeDifference || eventTime(right) - eventTime(left);
  });
}


function mergeEpisodes(...episodeGroups) {
  const byId = new Map();
  episodeGroups.flat().forEach((episode) => {
    if (!episode || typeof episode !== "object") return;
    const identity = episodeIdentity(episode);
    const current = byId.get(identity);
    if (!current || eventTime(episode) >= eventTime(current)) {
      byId.set(identity, episode);
    }
  });
  return sortEpisodes([...byId.values()]);
}


function normalizeRealtimeEpisode(payload) {
  const episode = payload?.episode;
  if (!episode || typeof episode !== "object" || episode._id == null) return null;

  if (payload.action !== "ACTIVE" || typeof payload.source_event_id !== "string") {
    return episode;
  }

  const knownDisconnectIds = getEpisodeDisconnectEventIds(episode);
  if (knownDisconnectIds.includes(payload.source_event_id)) return episode;
  return {
    ...episode,
    additional_disconnect_event_ids: [
      ...(Array.isArray(episode.additional_disconnect_event_ids)
        ? episode.additional_disconnect_event_ids
        : []),
      payload.source_event_id,
    ],
  };
}


export function useHealthAlarmNotifications(user) {
  const storageKey = getHealthAlarmUserKey(user);
  const initialReadState = useRef(loadHealthAlarmReadState(storageKey));
  const initializedRef = useRef(initialReadState.current.initialized);
  const readEventIdsRef = useRef(new Set(initialReadState.current.readEventIds));
  const episodesRef = useRef([]);
  const disposedRef = useRef(false);
  const lifecycleIdRef = useRef(0);
  const syncPromiseRef = useRef(null);

  const [episodes, setEpisodes] = useState([]);
  const [readEventIds, setReadEventIds] = useState(
    () => new Set(initialReadState.current.readEventIds)
  );
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [connectionStatus, setConnectionStatus] = useState("connecting");

  const replaceEpisodes = useCallback((nextEpisodes) => {
    episodesRef.current = nextEpisodes;
    setEpisodes(nextEpisodes);
  }, []);

  const commitReadState = useCallback(
    (nextReadIds, initialized = initializedRef.current) => {
      initializedRef.current = initialized;
      const persistedIds = saveHealthAlarmReadState(
        storageKey,
        initialized,
        nextReadIds
      );
      readEventIdsRef.current = persistedIds;
      setReadEventIds(persistedIds);
    },
    [storageKey]
  );

  const synchronize = useCallback(
    async ({ showLoading = false } = {}) => {
      if (syncPromiseRef.current) return syncPromiseRef.current;

      if (showLoading && !disposedRef.current) setLoading(true);
      const syncPromise = (async () => {
        try {
          const [activeEpisodes, recentEpisodes] = await Promise.all([
            getActiveHealthAlarms(),
            getRecentHealthAlarms(200),
          ]);
          if (disposedRef.current) return;

          const nextEpisodes = mergeEpisodes(activeEpisodes, recentEpisodes);
          replaceEpisodes(nextEpisodes);

          if (!initializedRef.current) {
            const baselineReadIds = new Set(readEventIdsRef.current);
            nextEpisodes
              .filter((episode) => episode.status !== "ACTIVE")
              .forEach((episode) => {
                getEpisodeDisconnectEventIds(episode).forEach((eventId) =>
                  baselineReadIds.add(eventId)
                );
              });
            commitReadState(baselineReadIds, true);
          }
          setError(null);
        } catch (requestError) {
          if (!disposedRef.current) {
            console.error("[HEALTH ALARM] Synchronization failed:", requestError);
            setError(requestError);
          }
        } finally {
          if (!disposedRef.current) setLoading(false);
        }
      })();

      syncPromiseRef.current = syncPromise;
      try {
        await syncPromise;
      } finally {
        if (syncPromiseRef.current === syncPromise) syncPromiseRef.current = null;
      }
    },
    [commitReadState, replaceEpisodes]
  );

  const handleRealtimePayload = useCallback(
    (payload) => {
      if (payload?.type !== "health_alarm") return;
      if (payload.action !== "ACTIVE" && payload.action !== "RESOLVED") return;

      const episode = normalizeRealtimeEpisode(payload);
      if (!episode) return;
      replaceEpisodes(mergeEpisodes(episodesRef.current, [episode]));
    },
    [replaceEpisodes]
  );

  useEffect(() => {
    const lifecycleId = lifecycleIdRef.current + 1;
    lifecycleIdRef.current = lifecycleId;
    disposedRef.current = false;
    let websocket = null;
    let reconnectTimer = null;
    const isCurrentLifecycle = () =>
      !disposedRef.current && lifecycleIdRef.current === lifecycleId;

    const scheduleReconnect = () => {
      if (!isCurrentLifecycle() || reconnectTimer) return;
      reconnectTimer = window.setTimeout(() => {
        reconnectTimer = null;
        connect();
      }, RECONNECT_DELAY_MS);
    };

    const connect = () => {
      if (!isCurrentLifecycle()) return;
      setConnectionStatus("connecting");
      try {
        websocket = new WebSocket(getHealthAlarmWebSocketUrl());
      } catch (socketError) {
        console.error("[HEALTH ALARM] WebSocket creation failed:", socketError);
        setConnectionStatus("disconnected");
        scheduleReconnect();
        return;
      }

      websocket.onopen = () => {
        if (!isCurrentLifecycle()) return;
        setConnectionStatus("connected");
        void synchronize();
      };
      websocket.onmessage = (message) => {
        try {
          handleRealtimePayload(JSON.parse(message.data));
        } catch (parseError) {
          console.warn("[HEALTH ALARM] Invalid WebSocket payload:", parseError);
        }
      };
      websocket.onerror = () => {
        if (isCurrentLifecycle()) setConnectionStatus("disconnected");
      };
      websocket.onclose = () => {
        websocket = null;
        if (!isCurrentLifecycle()) return;
        setConnectionStatus("disconnected");
        scheduleReconnect();
      };
    };

    const handleVisibilityChange = () => {
      if (document.visibilityState === "visible") void synchronize();
    };

    const start = async () => {
      await synchronize({ showLoading: true });
      if (isCurrentLifecycle()) connect();
    };

    document.addEventListener("visibilitychange", handleVisibilityChange);
    void start();

    return () => {
      if (lifecycleIdRef.current === lifecycleId) disposedRef.current = true;
      document.removeEventListener("visibilitychange", handleVisibilityChange);
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      if (websocket) {
        websocket.close(1000, "Health alarm badge unmounted");
        websocket = null;
      }
    };
  }, [handleRealtimePayload, synchronize]);

  const markAllRead = useCallback(() => {
    const nextReadIds = new Set(readEventIdsRef.current);
    episodesRef.current.forEach((episode) => {
      getEpisodeDisconnectEventIds(episode).forEach((eventId) =>
        nextReadIds.add(eventId)
      );
    });
    commitReadState(nextReadIds, true);
  }, [commitReadState]);

  const unreadCount = episodes.reduce((count, episode) => {
    const isUnread = getEpisodeDisconnectEventIds(episode).some(
      (eventId) => !readEventIds.has(eventId)
    );
    return count + Number(isUnread);
  }, 0);

  const unreadActiveCount = episodes.reduce((count, episode) => {
    if (episode.status !== "ACTIVE") return count;
    const isUnread = getEpisodeDisconnectEventIds(episode).some(
      (eventId) => !readEventIds.has(eventId)
    );
    return count + Number(isUnread);
  }, 0);

  return {
    episodes,
    unreadCount,
    unreadActiveCount,
    loading,
    error,
    connectionStatus,
    markAllRead,
    refresh: () => synchronize({ showLoading: true }),
  };
}
