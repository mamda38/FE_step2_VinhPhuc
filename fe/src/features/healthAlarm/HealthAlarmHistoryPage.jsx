import { useEffect, useMemo, useState } from "react";
import {
  CameraOff,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  History,
  MonitorX,
  RefreshCw,
  WifiOff,
} from "lucide-react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import HealthAlarmHistoryDetails from "./HealthAlarmHistoryDetails";
import { HEALTH_ALARM_HISTORY_COPY } from "./healthAlarmHistoryCopy";
import { useHealthAlarmHistory } from "./useHealthAlarmHistory";


const PAGE_SIZES = [10, 20, 50, 100];
const AREAS = ["DCC", "MS2-1", "MS2-2", "PA", "WE"];


export default function HealthAlarmHistoryPage() {
  const { i18n } = useTranslation();
  const language = i18n.resolvedLanguage?.startsWith("en") ? "en" : "vi";
  const locale = language === "en" ? "en-US" : "vi-VN";
  const copy = HEALTH_ALARM_HISTORY_COPY[language];
  const [page, setPage] = useState(1);
  const [limit, setLimit] = useState(20);
  const [resourceType, setResourceType] = useState("");
  const [status, setStatus] = useState("");
  const [area, setArea] = useState("");

  const filters = useMemo(
    () => ({ page, limit, resourceType, status, area }),
    [area, limit, page, resourceType, status]
  );
  const {
    data,
    totalItems,
    totalPages,
    loading,
    error,
    refresh,
  } = useHealthAlarmHistory(filters);

  useEffect(() => {
    if (!loading && totalPages > 0 && page > totalPages) setPage(totalPages);
  }, [loading, page, totalPages]);

  const formatDate = (value) => {
    if (!value) return copy.noData;
    const parsed = new Date(value);
    if (Number.isNaN(parsed.getTime())) return String(value);
    return new Intl.DateTimeFormat(locale, {
      dateStyle: "short",
      timeStyle: "medium",
    }).format(parsed);
  };

  const formatDuration = (value) => {
    if (value == null || Number.isNaN(Number(value))) return copy.noData;
    return `${Math.round(Number(value))} ${copy.seconds}`;
  };

  const changeFilter = (setter) => (value) => {
    setter(value === "all" ? "" : value);
    setPage(1);
  };

  return (
    <div className="space-y-5 px-2 pb-8 pt-4 sm:px-4 lg:px-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <div className="flex items-center gap-3">
            <span className="rounded-xl bg-red-500/15 p-2 text-red-300 ring-1 ring-red-400/30">
              <History className="h-6 w-6" />
            </span>
            <h1 className="text-2xl font-semibold text-white lg:text-3xl">{copy.title}</h1>
          </div>
          <p className="mt-2 max-w-3xl text-sm text-slate-300">{copy.subtitle}</p>
        </div>
        <Button
          type="button"
          variant="outline"
          disabled={loading}
          onClick={refresh}
          className="self-start border-white/20 bg-white/10 text-white hover:bg-white/20 hover:text-white sm:self-auto"
        >
          <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
          {copy.refresh}
        </Button>
      </div>

      <section className="overflow-hidden rounded-2xl border border-white/20 bg-white/95 shadow-2xl backdrop-blur-xl">
        <div className="grid gap-3 border-b border-slate-200 p-4 md:grid-cols-[1fr_1fr_1fr_auto] md:items-end">
          <FilterSelect
            label={copy.resourceType}
            value={resourceType || "all"}
            onChange={changeFilter(setResourceType)}
            options={[
              ["all", copy.allResources],
              ["camera", copy.camera],
              ["client", copy.client],
            ]}
          />
          <FilterSelect
            label={copy.status}
            value={status || "all"}
            onChange={changeFilter(setStatus)}
            options={[
              ["all", copy.allStatuses],
              ["ACTIVE", copy.active],
              ["RESOLVED", copy.resolved],
            ]}
          />
          <FilterSelect
            label={copy.area}
            value={area || "all"}
            onChange={changeFilter(setArea)}
            options={[["all", copy.allAreas], ...AREAS.map((item) => [item, item])]}
          />
          <div className="rounded-xl bg-slate-100 px-4 py-2.5 text-sm text-slate-600">
            {copy.total}: <strong className="text-slate-900">{totalItems}</strong>
          </div>
        </div>

        {error ? (
          <div className="flex min-h-72 flex-col items-center justify-center gap-4 px-4 text-center">
            <WifiOff className="h-10 w-10 text-red-500" />
            <p className="text-sm text-slate-600">{copy.loadFailed}</p>
            <Button type="button" variant="outline" onClick={refresh}>{copy.retry}</Button>
          </div>
        ) : loading && data.length === 0 ? (
          <div className="space-y-3 p-5" aria-label={copy.loading}>
            {Array.from({ length: 8 }, (_, index) => (
              <Skeleton key={index} className="h-14 w-full rounded-lg" />
            ))}
          </div>
        ) : data.length === 0 ? (
          <div className="flex min-h-72 flex-col items-center justify-center gap-3 px-4 text-center text-slate-500">
            <CheckCircle2 className="h-12 w-12 text-emerald-500" />
            <p>{copy.empty}</p>
          </div>
        ) : (
          <>
            <Table className="min-w-[1050px] text-slate-700">
              <TableHeader className="bg-slate-50">
                <TableRow className="border-slate-200 hover:bg-slate-50">
                  <TableHead className="px-4 text-slate-600">{copy.resourceType}</TableHead>
                  <TableHead className="text-slate-600">{copy.status}</TableHead>
                  <TableHead className="text-slate-600">{copy.area}</TableHead>
                  <TableHead className="text-slate-600">{copy.receivedAt}</TableHead>
                  <TableHead className="text-slate-600">{copy.disconnectedAt}</TableHead>
                  <TableHead className="text-slate-600">{copy.resolvedAt}</TableHead>
                  <TableHead className="text-slate-600">{copy.duration}</TableHead>
                  <TableHead className="max-w-64 text-slate-600">{copy.message}</TableHead>
                  <TableHead className="pr-4 text-right text-slate-600">{copy.details}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody className={loading ? "opacity-55" : "opacity-100"}>
                {data.map((episode) => {
                  const active = episode.status === "ACTIVE";
                  const ResourceIcon = episode.resource_type === "camera" ? CameraOff : MonitorX;
                  return (
                    <TableRow key={episode._id} className="border-slate-100 hover:bg-slate-50/80">
                      <TableCell className="px-4">
                        <div className="flex items-center gap-2">
                          <span className={`rounded-lg p-2 ${active ? "bg-red-50 text-red-600" : "bg-slate-100 text-slate-600"}`}>
                            <ResourceIcon className="h-4 w-4" />
                          </span>
                          <span className="font-medium text-slate-900">
                            {episode.resource_type === "camera" ? copy.camera : copy.client} #{episode.resource_id}
                          </span>
                        </div>
                      </TableCell>
                      <TableCell>
                        <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-semibold ${
                          active ? "bg-red-100 text-red-700" : "bg-emerald-100 text-emerald-700"
                        }`}>
                          {active ? <WifiOff className="h-3.5 w-3.5" /> : <CheckCircle2 className="h-3.5 w-3.5" />}
                          {active ? copy.active : copy.resolved}
                        </span>
                      </TableCell>
                      <TableCell>{episode.areas?.length ? episode.areas.join(", ") : copy.noData}</TableCell>
                      <TableCell>{formatDate(episode.last_disconnect_received_at ?? (active ? episode.updated_at : episode.created_at))}</TableCell>
                      <TableCell>{formatDate(episode.started_at)}</TableCell>
                      <TableCell>{formatDate(episode.resolved_at)}</TableCell>
                      <TableCell>{formatDuration(episode.duration_seconds)}</TableCell>
                      <TableCell className="max-w-64 truncate" title={episode.last_disconnect_message ?? episode.message ?? ""}>
                        {episode.last_disconnect_message ?? episode.message ?? copy.noData}
                      </TableCell>
                      <TableCell className="pr-4 text-right">
                        <HealthAlarmHistoryDetails
                          episode={episode}
                          copy={copy}
                          formatDate={formatDate}
                          formatDuration={formatDuration}
                        />
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>

            <div className="flex flex-col gap-3 border-t border-slate-200 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex items-center gap-2 text-sm text-slate-600">
                <span>{copy.rowsPerPage}</span>
                <Select
                  value={String(limit)}
                  onValueChange={(value) => {
                    setLimit(Number(value));
                    setPage(1);
                  }}
                >
                  <SelectTrigger className="h-8 w-20 border-slate-200 bg-white text-slate-800">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent className="bg-white">
                    {PAGE_SIZES.map((size) => (
                      <SelectItem key={size} value={String(size)}>{size}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              <div className="flex items-center justify-between gap-2 sm:justify-end">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={loading || page <= 1}
                  aria-label={copy.previous}
                  onClick={() => setPage((value) => Math.max(1, value - 1))}
                  className="border-slate-200 bg-white text-slate-700"
                >
                  <ChevronLeft className="h-4 w-4" />
                  <span className="hidden sm:inline">{copy.previous}</span>
                </Button>
                <span className="min-w-24 text-center text-sm font-medium text-slate-700">
                  {copy.page} {page} {copy.of} {Math.max(totalPages, 1)}
                </span>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={loading || totalPages === 0 || page >= totalPages}
                  aria-label={copy.next}
                  onClick={() => setPage((value) => Math.min(totalPages, value + 1))}
                  className="border-slate-200 bg-white text-slate-700"
                >
                  <span className="hidden sm:inline">{copy.next}</span>
                  <ChevronRight className="h-4 w-4" />
                </Button>
              </div>
            </div>
          </>
        )}
      </section>
    </div>
  );
}


function FilterSelect({ label, value, onChange, options }) {
  return (
    <label className="grid gap-1.5 text-xs font-medium text-slate-600">
      {label}
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger className="w-full border-slate-200 bg-white text-slate-800">
          <SelectValue />
        </SelectTrigger>
        <SelectContent className="bg-white">
          {options.map(([optionValue, optionLabel]) => (
            <SelectItem key={optionValue} value={optionValue}>{optionLabel}</SelectItem>
          ))}
        </SelectContent>
      </Select>
    </label>
  );
}
