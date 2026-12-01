import { CameraOff, CheckCircle2, MonitorX, WifiOff } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";


function cameraIds(episode) {
  const details = episode?.disconnect_details ?? {};
  const values = details.last_camera_ids?.length
    ? details.last_camera_ids
    : details.camera_ids;
  return Array.isArray(values) ? values : [];
}


function DetailLine({ label, value, copy }) {
  return (
    <div className="grid gap-1 border-b border-slate-100 py-2 sm:grid-cols-[10rem_1fr] sm:gap-3">
      <dt className="text-xs font-medium text-slate-500">{label}</dt>
      <dd className="break-words text-sm text-slate-800">{value || copy.noData}</dd>
    </div>
  );
}


export default function HealthAlarmHistoryDetails({
  episode,
  copy,
  formatDate,
  formatDuration,
}) {
  const active = episode.status === "ACTIVE";
  const ResourceIcon = episode.resource_type === "camera" ? CameraOff : MonitorX;
  const relatedCameraIds = cameraIds(episode);
  const details = episode.disconnect_details ?? {};

  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="border-slate-200 bg-white text-slate-700 hover:bg-slate-100"
        >
          {copy.details}
        </Button>
      </DialogTrigger>
      <DialogContent className="max-h-[85vh] overflow-y-auto border-slate-200 bg-white text-slate-900 sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 pr-8">
            <ResourceIcon className="h-5 w-5 text-red-600" />
            {episode.resource_type === "camera" ? copy.camera : copy.client} #{episode.resource_id}
          </DialogTitle>
          <DialogDescription>
            {episode.areas?.length ? episode.areas.join(", ") : copy.noData}
          </DialogDescription>
        </DialogHeader>

        <div
          className={`flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-semibold ${
            active ? "bg-red-50 text-red-700" : "bg-emerald-50 text-emerald-700"
          }`}
        >
          {active ? <WifiOff className="h-4 w-4" /> : <CheckCircle2 className="h-4 w-4" />}
          {active ? copy.active : copy.resolved}
        </div>

        <dl>
          <DetailLine label={copy.receivedAt} value={formatDate(episode.last_disconnect_received_at ?? (active ? episode.updated_at : episode.created_at))} copy={copy} />
          <DetailLine label={copy.disconnectedAt} value={formatDate(episode.started_at)} copy={copy} />
          <DetailLine label={copy.resolvedAt} value={formatDate(episode.resolved_at)} copy={copy} />
          <DetailLine label={copy.duration} value={formatDuration(episode.duration_seconds)} copy={copy} />
          <DetailLine label={copy.reason} value={details.reason ? String(details.reason) : null} copy={copy} />
          <DetailLine
            label={copy.relatedCameras}
            value={relatedCameraIds.length ? relatedCameraIds.join(", ") : null}
            copy={copy}
          />
          <DetailLine
            label={copy.missingCameras}
            value={episode.missing_camera_ids?.length ? episode.missing_camera_ids.join(", ") : null}
            copy={copy}
          />
          <DetailLine label={copy.disconnectEvent} value={episode.disconnect_event_id} copy={copy} />
          <DetailLine label={copy.connectEvent} value={episode.connect_event_id} copy={copy} />
          <DetailLine label={copy.message} value={episode.message} copy={copy} />
        </dl>

        {Object.keys(details).length > 0 && (
          <section>
            <h3 className="mb-2 text-sm font-semibold text-slate-800">{copy.technicalDetails}</h3>
            <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-3 text-xs text-slate-100">
              {JSON.stringify(details, null, 2)}
            </pre>
          </section>
        )}
      </DialogContent>
    </Dialog>
  );
}
