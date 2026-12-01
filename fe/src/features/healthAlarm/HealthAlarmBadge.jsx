import { useMemo, useState } from "react";
import {
  CameraOff,
  CheckCircle2,
  MonitorX,
  RefreshCw,
  Siren,
  WifiOff,
} from "lucide-react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { HEALTH_ALARM_COPY } from "./healthAlarmCopy";
import { useHealthAlarmNotifications } from "./useHealthAlarmNotifications";


function formatDate(value, locale) {
  if (!value) return "—";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return String(value);
  return new Intl.DateTimeFormat(locale, {
    dateStyle: "short",
    timeStyle: "medium",
  }).format(parsed);
}


function formatDuration(value, copy) {
  if (value == null || Number.isNaN(Number(value))) return "—";
  return `${Math.round(Number(value))} ${copy.seconds}`;
}


function relatedCameraIds(episode) {
  const details = episode?.disconnect_details ?? {};
  const values = details.last_camera_ids?.length
    ? details.last_camera_ids
    : details.camera_ids;
  return Array.isArray(values) ? values : [];
}


function AlarmCard({ episode, copy, locale }) {
  const active = episode.status === "ACTIVE";
  const ResourceIcon = episode.resource_type === "camera" ? CameraOff : MonitorX;
  const cameraIds = relatedCameraIds(episode);
  const details = episode.last_disconnect_details ?? episode.disconnect_details ?? {};
  const message = episode.last_disconnect_message ?? episode.message;

  return (
    <article
      className={`rounded-xl border p-3 ${
        active
          ? "border-red-300/60 bg-red-50/95"
          : "border-emerald-200/70 bg-emerald-50/90"
      }`}
    >
      <div className="flex items-start gap-3">
        <div
          className={`mt-0.5 rounded-lg p-2 ${
            active ? "bg-red-100 text-red-600" : "bg-emerald-100 text-emerald-600"
          }`}
        >
          <ResourceIcon className="h-4 w-4" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold text-slate-900">
                {episode.resource_type === "camera" ? copy.camera : copy.client} #{episode.resource_id}
              </p>
              <p className="mt-0.5 text-xs text-slate-600">
                {copy.area}: {episode.areas?.length ? episode.areas.join(", ") : "—"}
              </p>
            </div>
            <span
              className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-1 text-[11px] font-semibold ${
                active
                  ? "bg-red-100 text-red-700"
                  : "bg-emerald-100 text-emerald-700"
              }`}
            >
              {active ? <WifiOff className="h-3 w-3" /> : <CheckCircle2 className="h-3 w-3" />}
              {active ? copy.active : copy.resolved}
            </span>
          </div>

          <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
            <dt className="text-slate-500">{copy.receivedAt}</dt>
            <dd className="text-right text-slate-800">
              {formatDate(episode.last_disconnect_received_at ?? (active ? episode.updated_at : episode.created_at), locale)}
            </dd>
            <dt className="text-slate-500">{copy.disconnectedAt}</dt>
            <dd className="text-right text-slate-800">{formatDate(episode.started_at, locale)}</dd>
            {!active && (
              <>
                <dt className="text-slate-500">{copy.resolvedAt}</dt>
                <dd className="text-right text-slate-800">{formatDate(episode.resolved_at, locale)}</dd>
                <dt className="text-slate-500">{copy.duration}</dt>
                <dd className="text-right text-slate-800">{formatDuration(episode.duration_seconds, copy)}</dd>
              </>
            )}
            {details.reason && (
              <>
                <dt className="text-slate-500">{copy.reason}</dt>
                <dd className="break-words text-right text-slate-800">{String(details.reason)}</dd>
              </>
            )}
            {cameraIds.length > 0 && (
              <>
                <dt className="text-slate-500">{copy.cameras}</dt>
                <dd className="break-words text-right text-slate-800">{cameraIds.join(", ")}</dd>
              </>
            )}
          </dl>

          {message && (
            <p className="mt-2 rounded-lg bg-white/70 px-2 py-1.5 text-xs text-slate-700">
              <span className="font-medium">{copy.message}: </span>
              {message}
            </p>
          )}

          {Object.keys(details).length > 0 && (
            <details className="mt-2 text-xs text-slate-600">
              <summary className="cursor-pointer select-none font-medium text-slate-700">
                {copy.rawDetails}
              </summary>
              <pre className="mt-1 max-h-32 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-900 p-2 text-[10px] text-slate-100">
                {JSON.stringify(details, null, 2)}
              </pre>
            </details>
          )}
        </div>
      </div>
    </article>
  );
}


export default function HealthAlarmBadge({ user, placement = "floating" }) {
  const { i18n } = useTranslation();
  const language = i18n.resolvedLanguage?.startsWith("en") ? "en" : "vi";
  const locale = language === "en" ? "en-US" : "vi-VN";
  const copy = HEALTH_ALARM_COPY[language];
  const [open, setOpen] = useState(false);
  const {
    episodes,
    unreadCount,
    unreadActiveCount,
    loading,
    error,
    connectionStatus,
    markAllRead,
    refresh,
  } = useHealthAlarmNotifications(user);
  const activeCount = useMemo(
    () => episodes.filter((episode) => episode.status === "ACTIVE").length,
    [episodes]
  );

  const handleOpenChange = (nextOpen) => {
    setOpen(nextOpen);
    if (nextOpen) markAllRead();
  };

  const isHeader = placement === "header";
  const hasUnreadActiveAlarms = unreadActiveCount > 0;

  // The header button stays visible even without new alerts.
  // Floating alerts hide once all active alerts have been read.
  if (!isHeader && !open && !hasUnreadActiveAlarms) return null;

  return (
    <Popover open={open} onOpenChange={handleOpenChange}>
      <PopoverTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label={copy.openLabel}
          title={copy.openLabel}
          className={isHeader
            ? "header-button-neumorphism relative h-8 w-8 shrink-0 overflow-visible rounded-full border-none text-white lg:h-9 lg:w-9 " + (hasUnreadActiveAlarms ? "bg-red-600 hover:bg-red-700" : "bg-transparent hover:bg-white/10")
            : "fixed bottom-4 right-4 z-40 h-14 w-14 overflow-visible rounded-full border-4 border-white/90 bg-gradient-to-br from-red-400 via-red-500 to-red-700 text-white shadow-[0_0_0_5px_rgba(239,68,68,0.18),0_8px_28px_rgba(220,38,38,0.55)] transition-transform hover:scale-105 hover:bg-red-600 lg:bottom-6 lg:right-6 lg:h-16 lg:w-16"
          }
        >
          {hasUnreadActiveAlarms && (
            <span className="pointer-events-none absolute inset-0 -z-10 animate-ping rounded-full bg-red-500/35" />
          )}
          {!isHeader && <span className="pointer-events-none absolute inset-1 rounded-full border border-white/35" />}
          <Siren className={"relative " + (isHeader ? "h-4 w-4 lg:h-5 lg:w-5" : "h-7 w-7 lg:h-8 lg:w-8") + (hasUnreadActiveAlarms ? " animate-pulse" : "")} />
          {unreadActiveCount > 0 && (
            <span className="absolute -right-2 -top-2 inline-flex min-h-5 min-w-5 items-center justify-center rounded-full bg-red-600 px-1 text-[11px] font-bold leading-none text-white shadow-lg ring-2 ring-white">
              {unreadActiveCount > 99 ? "99+" : unreadActiveCount}
            </span>
          )}
        </Button>
      </PopoverTrigger>
      <PopoverContent
        align="end"
        side={isHeader ? "bottom" : "top"}
        sideOffset={8}
        className="w-[min(28rem,calc(100vw-1rem))] border-white/20 bg-white/95 p-0 shadow-2xl backdrop-blur-xl"
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">{copy.title}</h3>
            <p className="mt-0.5 text-xs text-slate-500">
              {activeCount} {copy.active.toLowerCase()} · {unreadCount} {copy.unread}
            </p>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            disabled={loading}
            aria-label={copy.refresh}
            title={copy.refresh}
            onClick={() => void refresh()}
            className="h-8 w-8 text-slate-600 hover:bg-slate-100"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
          </Button>
        </div>

        <div className="flex items-center gap-2 border-b border-slate-100 px-4 py-2 text-[11px] text-slate-500">
          <span
            className={`h-2 w-2 rounded-full ${
              connectionStatus === "connected" ? "bg-emerald-500" : "bg-amber-500"
            }`}
          />
          {connectionStatus === "connected" ? copy.connected : copy.disconnected}
        </div>

        <div className="max-h-[min(34rem,70vh)] space-y-2 overflow-y-auto p-3">
          {error && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
              {copy.loadFailed}
            </div>
          )}
          {loading && episodes.length === 0 ? (
            <div className="py-10 text-center text-sm text-slate-500">{copy.loading}</div>
          ) : episodes.length === 0 ? (
            <div className="py-10 text-center text-sm text-slate-500">{copy.empty}</div>
          ) : (
            episodes.map((episode) => (
              <AlarmCard
                key={episode._id ?? `${episode.resource_key}:${episode.disconnect_event_id}`}
                episode={episode}
                copy={copy}
                locale={locale}
              />
            ))
          )}
        </div>
      </PopoverContent>
    </Popover>
  );
}
