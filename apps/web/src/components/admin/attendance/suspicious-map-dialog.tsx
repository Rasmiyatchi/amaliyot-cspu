import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { Fragment, useEffect, useMemo } from "react";
import { useTranslation } from "react-i18next";
import { Circle, CircleMarker, MapContainer, TileLayer, Tooltip, useMap } from "react-leaflet";

import { formatTashkentTime } from "@/components/attendance/attendance-date-utils";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { dateLocale } from "@/i18n";
import type { SuspiciousDay, SuspiciousEvent } from "@/lib/api/types";

/** Geo-fence — talaba kartasidagi bilan bir xil rang */
const FENCE_COLOR = "#4f46e5";
const CHECK_IN_COLOR = "#0284c7";
const CHECK_OUT_COLOR = "#c026d3";

type Located = SuspiciousEvent & { lat: number; lng: number };

const located = (events: SuspiciousEvent[]): Located[] =>
  events.filter((e): e is Located => e.lat !== null && e.lng !== null);

function FitBounds({ points }: { points: L.LatLngBounds }) {
  const map = useMap();
  useEffect(() => {
    map.fitBounds(points, { padding: [28, 28], maxZoom: 19 });
  }, [map, points]);
  return null;
}

function InvalidateOnResize() {
  const map = useMap();
  useEffect(() => {
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => map.invalidateSize());
    observer.observe(map.getContainer());
    return () => observer.disconnect();
  }, [map]);
  return null;
}

type Props = { day: SuspiciousDay | null; onClose: () => void };

/** Shubhali kun xaritada: obyekt markazi + radius, kelish/ketish nuqtalari va ularning aniqligi. */
export function SuspiciousMapDialog({ day, onClose }: Props) {
  const { t } = useTranslation();
  const locale = dateLocale();
  const events = useMemo(() => located(day?.events ?? []), [day]);
  const centerLat = day?.organization_geo_lat ?? null;
  const centerLng = day?.organization_geo_lng ?? null;
  const radius = day?.organization_geo_radius_m ?? 100;

  const bounds = useMemo(() => {
    const all = [
      ...(centerLat !== null && centerLng !== null
        ? [L.latLng(centerLat, centerLng).toBounds(radius * 2 + 40)]
        : []),
      ...events.map((e) => L.latLng(e.lat, e.lng).toBounds(Math.max(30, e.accuracy_m ?? 0) * 2)),
    ];
    return all.reduce<L.LatLngBounds | null>((acc, b) => (acc ? acc.extend(b) : b), null);
  }, [centerLat, centerLng, radius, events]);

  if (!day) return null;
  const center =
    centerLat !== null && centerLng !== null ? { lat: centerLat, lng: centerLng } : null;
  const start = center ?? events[0] ?? null;

  return (
    <Dialog open={!!day} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle className="text-left">{day.student_full_name ?? "—"}</DialogTitle>
          <DialogDescription>
            {day.date} · {day.organization_name ?? day.area_name ?? "—"}
          </DialogDescription>
        </DialogHeader>

        {start && bounds ? (
          <div className="overflow-hidden rounded-lg border border-border" style={{ height: 360 }}>
            <MapContainer
              center={[start.lat, start.lng]}
              zoom={17}
              scrollWheelZoom
              style={{ height: "100%", width: "100%" }}
            >
              <TileLayer
                attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
                url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                maxZoom={19}
              />
              {center && (
                <>
                  <Circle
                    center={[center.lat, center.lng]}
                    radius={radius}
                    pathOptions={{
                      color: FENCE_COLOR,
                      fillColor: FENCE_COLOR,
                      fillOpacity: 0.08,
                      weight: 2,
                    }}
                  />
                  <CircleMarker
                    center={[center.lat, center.lng]}
                    radius={5}
                    pathOptions={{
                      color: FENCE_COLOR,
                      fillColor: "#ffffff",
                      fillOpacity: 1,
                      weight: 3,
                    }}
                  >
                    <Tooltip>{t("attendanceSuspicious.map.center")}</Tooltip>
                  </CircleMarker>
                </>
              )}
              {events.map((e) => {
                const color = e.kind === "check_in" ? CHECK_IN_COLOR : CHECK_OUT_COLOR;
                return (
                  <Fragment key={e.id}>
                    {e.accuracy_m !== null && e.accuracy_m > 0 && (
                      <Circle
                        center={[e.lat, e.lng]}
                        radius={e.accuracy_m}
                        pathOptions={{
                          color,
                          fillColor: color,
                          fillOpacity: 0.06,
                          weight: 1,
                          dashArray: "4 4",
                        }}
                      />
                    )}
                    <CircleMarker
                      center={[e.lat, e.lng]}
                      radius={7}
                      pathOptions={{
                        color: "#ffffff",
                        fillColor: color,
                        fillOpacity: 1,
                        weight: 2,
                      }}
                    >
                      <Tooltip>
                        {e.kind === "check_in"
                          ? t("attendanceSuspicious.checkIn")
                          : t("attendanceSuspicious.checkOut")}{" "}
                        {formatTashkentTime(e.event_at, locale)}
                        {e.accuracy_m !== null && ` · ±${Math.round(e.accuracy_m)} m`}
                      </Tooltip>
                    </CircleMarker>
                  </Fragment>
                );
              })}
              <FitBounds points={bounds} />
              <InvalidateOnResize />
            </MapContainer>
          </div>
        ) : (
          <div className="rounded-md border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
            {t("attendanceSuspicious.map.noPoints")}
          </div>
        )}

        <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full" style={{ background: CHECK_IN_COLOR }} />
            {t("attendanceSuspicious.checkIn")}
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full" style={{ background: CHECK_OUT_COLOR }} />
            {t("attendanceSuspicious.checkOut")}
          </span>
          {center && (
            <span className="flex items-center gap-1.5">
              <span
                className="h-2.5 w-2.5 rounded-full border-2 bg-white"
                style={{ borderColor: FENCE_COLOR }}
              />
              {t("attendanceSuspicious.map.legendCenter", { m: radius })}
            </span>
          )}
          <span>{t("attendanceSuspicious.map.legendAccuracy")}</span>
        </div>
      </DialogContent>
    </Dialog>
  );
}
