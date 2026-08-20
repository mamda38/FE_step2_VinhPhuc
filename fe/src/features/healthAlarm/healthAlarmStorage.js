const STORAGE_PREFIX = "health-alarm-notifications:v1";
const MAX_STORED_EVENT_IDS = 5000;


export function getHealthAlarmUserKey(user) {
  const identity = user?._id ?? user?.id ?? user?.username ?? "anonymous";
  return `${STORAGE_PREFIX}:${encodeURIComponent(String(identity))}`;
}


export function loadHealthAlarmReadState(storageKey) {
  try {
    const rawValue = localStorage.getItem(storageKey);
    if (!rawValue) {
      return { initialized: false, readEventIds: [] };
    }
    const parsed = JSON.parse(rawValue);
    return {
      initialized: parsed?.initialized === true,
      readEventIds: Array.isArray(parsed?.readEventIds)
        ? parsed.readEventIds.filter((eventId) => typeof eventId === "string")
        : [],
    };
  } catch (error) {
    console.warn("[HEALTH ALARM] Cannot read notification state:", error);
    return { initialized: false, readEventIds: [] };
  }
}


export function saveHealthAlarmReadState(storageKey, initialized, readEventIds) {
  try {
    const boundedIds = Array.from(readEventIds).slice(-MAX_STORED_EVENT_IDS);
    localStorage.setItem(
      storageKey,
      JSON.stringify({
        initialized,
        readEventIds: boundedIds,
        updatedAt: new Date().toISOString(),
      })
    );
    return new Set(boundedIds);
  } catch (error) {
    console.warn("[HEALTH ALARM] Cannot save notification state:", error);
    return new Set(readEventIds);
  }
}


export function getEpisodeDisconnectEventIds(episode) {
  const eventIds = [
    episode?.disconnect_event_id,
    ...(Array.isArray(episode?.additional_disconnect_event_ids)
      ? episode.additional_disconnect_event_ids
      : []),
  ];
  return [...new Set(eventIds.filter((eventId) => typeof eventId === "string"))];
}
