import {
  ChevronLeft,
  ChevronRight,
  Eye,
  Map as MapIcon,
  RotateCcw,
  Search,
  ShieldAlert,
  ShieldCheck,
  X,
  XCircle,
} from "lucide-react";
import { Suspense, lazy, useCallback, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { AttendanceStatusBadge } from "@/components/admin/attendance/attendance-status-badge";
import { DayDetailDialog } from "@/components/admin/attendance/day-detail-dialog";
import {
  formatTashkentDateTime,
  formatTashkentTime,
} from "@/components/attendance/attendance-date-utils";
import { describeRequestError } from "@/components/attendance/request-error";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { TableSkeleton } from "@/components/ui/loading-skeletons";
import { PromptDialog } from "@/components/ui/prompt-dialog";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useDebounce } from "@/hooks/use-debounce";
import { dateLocale } from "@/i18n";
import { useFaculties } from "@/lib/api/academic";
import {
  useRejectDay,
  useSetSuspiciousDismissed,
  useSuspiciousDays,
  type SuspiciousFilters,
} from "@/lib/api/attendance";
import type {
  GeoRiskFlag,
  SuspiciousDay,
  SuspiciousEvent,
  SuspiciousSort,
  SuspiciousState,
} from "@/lib/api/types";
import { cn } from "@/lib/utils";
import { useAuthStore } from "@/stores/auth";

// Leaflet faqat xarita ochilganda yuklanadi — davomat sahifasi yengil qoladi
const SuspiciousMapDialog = lazy(() =>
  import("@/components/admin/attendance/suspicious-map-dialog").then((m) => ({
    default: m.SuspiciousMapDialog,
  })),
);

const ALL = "__all__";
const PAGE_SIZE = 25;
/** Server bilan bir xil tartib — kuchliroq belgilar oldinda */
const FLAGS: GeoRiskFlag[] = [
  "repeated_point",
  "frozen_series",
  "zero_accuracy",
  "at_center",
  "constant_accuracy",
];
/** Soxta GPS'ga deyarli xos belgilar (qolganlari — ehtimol) */
const STRONG_FLAGS: ReadonlySet<GeoRiskFlag> = new Set([
  "repeated_point",
  "frozen_series",
  "zero_accuracy",
]);
const STATES: SuspiciousState[] = ["open", "red", "dismissed", "all"];
const SORTS: SuspiciousSort[] = ["student", "recent"];

const fmtM = (v: number | null | undefined): string =>
  v === null || v === undefined ? "—" : v < 10 ? v.toFixed(1) : String(Math.round(v));

function EventLine({ event: e }: { event: SuspiciousEvent }) {
  const { t } = useTranslation();
  const has = (f: GeoRiskFlag) => e.flags.includes(f);
  const meta = e.geo_meta;
  const alarm = "font-semibold text-destructive";
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-muted-foreground">
      <span className="font-medium text-foreground">
        {e.kind === "check_in"
          ? t("attendanceSuspicious.checkIn")
          : t("attendanceSuspicious.checkOut")}{" "}
        {formatTashkentTime(e.event_at, dateLocale())}
      </span>
      {e.accuracy_m !== null && (
        <span className={cn(has("zero_accuracy") && alarm)}>± {fmtM(e.accuracy_m)} m</span>
      )}
      {e.distance_m !== null && (
        <span className={cn(has("at_center") && alarm)}>
          {t("attendanceSuspicious.fromCenter", { m: fmtM(e.distance_m) })}
        </span>
      )}
      {meta ? (
        <span className={cn((has("frozen_series") || has("constant_accuracy")) && alarm)}>
          {t("attendanceSuspicious.series", {
            n: meta.n,
            s: meta.span_s ?? 0,
            spread: fmtM(meta.spread_m),
          })}
        </span>
      ) : (
        <span>{t("attendanceSuspicious.noSeries")}</span>
      )}
      {e.repeat_count > 0 && (
        <span className={alarm}>{t("attendanceSuspicious.repeated", { n: e.repeat_count })}</span>
      )}
    </div>
  );
}

/**
 * "Shubhali" tab — soxta GPS belgilari bor kunlar (kuzatish rejimi: hech kim bloklanmaydi).
 * Ko'rish — admin (fakultet admini o'z fakulteti); qizil qilish va "shubhasiz" — super admin.
 */
export function AttendanceSuspiciousTab() {
  const { t } = useTranslation();
  const locale = dateLocale();
  const isSuperAdmin = useAuthStore((s) => s.user?.role) === "super_admin";

  const [search, setSearch] = useState("");
  const debouncedSearch = useDebounce(search.trim(), 350);
  const [filters, setFilters] = useState<SuspiciousFilters>({ state: "open", sort: "student" });
  const [page, setPage] = useState(1);
  const [showLegend, setShowLegend] = useState(false);
  const [detailDay, setDetailDay] = useState<SuspiciousDay | null>(null);
  const [mapDay, setMapDay] = useState<SuspiciousDay | null>(null);
  const [redDay, setRedDay] = useState<SuspiciousDay | null>(null);

  const patch = useCallback((p: Partial<SuspiciousFilters>) => {
    setFilters((prev) => ({ ...prev, ...p }));
    setPage(1);
  }, []);

  const { data, isPending, error, isFetching } = useSuspiciousDays(
    { ...filters, search: debouncedSearch || undefined },
    page,
    PAGE_SIZE,
  );
  const items = data?.items ?? [];
  const totalPages = Math.max(1, Math.ceil((data?.total ?? 0) / PAGE_SIZE));
  const faculties = useFaculties();
  const reject = useRejectDay();
  const dismiss = useSetSuspiciousDismissed();

  const flagLabel = (f: GeoRiskFlag) => t(`attendanceSuspicious.flags.${f}.label`);
  const hasFilters =
    !!search || !!filters.flag || !!filters.date_from || !!filters.date_to || !!filters.faculty_id;

  const setDismissed = async (day: SuspiciousDay, dismissed: boolean) => {
    try {
      await dismiss.mutateAsync({ dayId: day.id, dismissed });
      toast.success(
        dismissed
          ? t("attendanceSuspicious.dismissedToast")
          : t("attendanceSuspicious.restoredToast"),
      );
    } catch (e) {
      toast.error(describeRequestError(e, t));
    }
  };

  return (
    <div className="space-y-4 pt-4">
      <Alert>
        <AlertDescription className="space-y-1.5">
          <div className="flex items-center gap-2 font-medium text-foreground">
            <ShieldAlert className="h-4 w-4 shrink-0 text-amber-600" />
            {t("attendanceSuspicious.observeTitle")}
          </div>
          <p className="text-sm text-muted-foreground">{t("attendanceSuspicious.observeText")}</p>
          <button
            type="button"
            onClick={() => setShowLegend((v) => !v)}
            aria-expanded={showLegend}
            className="text-sm font-medium text-primary hover:underline"
          >
            {t("attendanceSuspicious.legendToggle")}
          </button>
          {showLegend && (
            <ul className="space-y-1 text-sm">
              {FLAGS.map((f) => (
                <li key={f}>
                  <span className="font-medium text-foreground">{flagLabel(f)}</span> —{" "}
                  <span className="text-muted-foreground">
                    {t(`attendanceSuspicious.flags.${f}.desc`)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </AlertDescription>
      </Alert>

      <div className="relative">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
        <Input
          type="search"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
          placeholder={t("attendanceSuspicious.searchPlaceholder")}
          aria-label={t("common.search")}
          className="pl-9"
          autoComplete="off"
        />
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <div>
          <Label htmlFor="susp-state" className="text-xs">
            {t("attendanceSuspicious.stateLabel")}
          </Label>
          <Select
            value={filters.state ?? "open"}
            onValueChange={(v) => patch({ state: v as SuspiciousState })}
          >
            <SelectTrigger id="susp-state" className="mt-1">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {STATES.map((s) => (
                <SelectItem key={s} value={s}>
                  {t(`attendanceSuspicious.states.${s}`)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div>
          <Label htmlFor="susp-sort" className="text-xs">
            {t("attendanceSuspicious.sortLabel")}
          </Label>
          <Select
            value={filters.sort ?? "student"}
            onValueChange={(v) => patch({ sort: v as SuspiciousSort })}
          >
            <SelectTrigger id="susp-sort" className="mt-1">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {SORTS.map((s) => (
                <SelectItem key={s} value={s}>
                  {t(`attendanceSuspicious.sorts.${s}`)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        {isSuperAdmin && (
          <div>
            <Label htmlFor="susp-faculty" className="text-xs">
              {t("common.faculty")}
            </Label>
            <Select
              value={filters.faculty_id ?? ALL}
              onValueChange={(v) => patch({ faculty_id: v === ALL ? undefined : v })}
            >
              <SelectTrigger id="susp-faculty" className="mt-1">
                <SelectValue />
              </SelectTrigger>
              <SelectContent className="max-h-[300px]">
                <SelectItem value={ALL}>{t("adminAttendance.allFaculties")}</SelectItem>
                {(faculties.data?.items ?? []).map((f) => (
                  <SelectItem key={f.id} value={f.id}>
                    {f.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        )}

        <div>
          <Label htmlFor="susp-date-from" className="text-xs">
            {t("adminAttendance.dateFrom")}
          </Label>
          <Input
            id="susp-date-from"
            type="date"
            value={filters.date_from ?? ""}
            onChange={(e) => patch({ date_from: e.target.value || undefined })}
            className="mt-1"
          />
        </div>

        <div>
          <Label htmlFor="susp-date-to" className="text-xs">
            {t("adminAttendance.dateTo")}
          </Label>
          <Input
            id="susp-date-to"
            type="date"
            value={filters.date_to ?? ""}
            onChange={(e) => patch({ date_to: e.target.value || undefined })}
            className="mt-1"
          />
        </div>
      </div>

      {data && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-muted-foreground">
            {t("attendanceSuspicious.summary", {
              days: data.summary.days,
              students: data.summary.students,
            })}
            {!filters.date_from &&
              !filters.date_to &&
              ` · ${t("attendanceSuspicious.defaultRange")}`}
          </span>
          {FLAGS.map((f) => {
            const n = data.summary.by_flag[f] ?? 0;
            const active = filters.flag === f;
            return (
              <button
                key={f}
                type="button"
                onClick={() => patch({ flag: active ? undefined : f })}
                disabled={n === 0 && !active}
                aria-pressed={active}
                title={t(`attendanceSuspicious.flags.${f}.desc`)}
                className={cn(
                  "rounded-full border px-2.5 py-0.5 text-xs font-medium transition-colors",
                  active
                    ? "border-primary bg-primary text-primary-foreground"
                    : "border-border hover:bg-muted disabled:cursor-default disabled:opacity-50 disabled:hover:bg-transparent",
                )}
              >
                {flagLabel(f)} · {n}
              </button>
            );
          })}
          {hasFilters && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setSearch("");
                setFilters((prev) => ({ state: prev.state, sort: prev.sort }));
                setPage(1);
              }}
            >
              <X className="h-4 w-4" />
              {t("common.clear")}
            </Button>
          )}
        </div>
      )}

      {isPending && !data && <TableSkeleton columns={4} rows={5} />}
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{describeRequestError(error, t)}</AlertDescription>
        </Alert>
      )}

      {data && items.length === 0 && (
        <div className="rounded-lg border border-border">
          <EmptyState
            icon={ShieldCheck}
            title={t("attendanceSuspicious.emptyTitle")}
            description={t("attendanceSuspicious.emptyText")}
          />
        </div>
      )}

      {items.length > 0 && (
        <ul className="space-y-3">
          {items.map((d) => (
            <li key={d.id} className="rounded-lg border border-border p-3 sm:p-4">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="font-medium">{d.student_full_name ?? "—"}</div>
                  <div className="text-xs text-muted-foreground">
                    {d.student_hemis_id ?? "—"} · {d.organization_name ?? d.area_name ?? "—"}
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {d.student_flagged_days > 1 && (
                    <Badge variant="outline">
                      {t("attendanceSuspicious.studentDays", { n: d.student_flagged_days })}
                    </Badge>
                  )}
                  <span className="font-mono text-sm">{d.date}</span>
                  <AttendanceStatusBadge status={d.status} />
                  {d.geo_dismissed_at && (
                    <Badge variant="secondary">{t("attendanceSuspicious.dismissedBadge")}</Badge>
                  )}
                </div>
              </div>

              <div className="mt-2 flex flex-wrap gap-1.5">
                {d.flags.map((f) => (
                  <Badge
                    key={f}
                    variant={STRONG_FLAGS.has(f) ? "destructive" : "warning"}
                    title={t(`attendanceSuspicious.flags.${f}.desc`)}
                  >
                    {flagLabel(f)}
                  </Badge>
                ))}
              </div>

              <div className="mt-2 space-y-1">
                {d.events.map((e) => (
                  <EventLine key={e.id} event={e} />
                ))}
              </div>

              {d.geo_dismissed_at && (
                <div className="mt-1 text-xs text-muted-foreground">
                  {t("attendanceSuspicious.dismissedBy", {
                    name: d.geo_dismissed_by_name ?? "—",
                    at: formatTashkentDateTime(d.geo_dismissed_at, locale),
                  })}
                </div>
              )}

              <div className="mt-3 flex flex-wrap gap-2">
                <Button size="sm" variant="outline" onClick={() => setMapDay(d)}>
                  <MapIcon className="h-4 w-4" />
                  {t("attendanceSuspicious.onMap")}
                </Button>
                <Button size="sm" variant="outline" onClick={() => setDetailDay(d)}>
                  <Eye className="h-4 w-4" />
                  {t("attendanceSuspicious.details")}
                </Button>
                {isSuperAdmin && d.status !== "red" && (
                  <Button size="sm" variant="destructive" onClick={() => setRedDay(d)}>
                    <XCircle className="h-4 w-4" />
                    {t("attendanceSuspicious.markRed")}
                  </Button>
                )}
                {isSuperAdmin &&
                  (d.geo_dismissed_at ? (
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={dismiss.isPending}
                      onClick={() => void setDismissed(d, false)}
                    >
                      <RotateCcw className="h-4 w-4" />
                      {t("attendanceSuspicious.restore")}
                    </Button>
                  ) : (
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={dismiss.isPending}
                      onClick={() => void setDismissed(d, true)}
                    >
                      <ShieldCheck className="h-4 w-4" />
                      {t("attendanceSuspicious.dismiss")}
                    </Button>
                  ))}
              </div>
            </li>
          ))}
        </ul>
      )}

      {data && data.total > PAGE_SIZE && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-muted-foreground">
          <div>
            {t("common.total")}: <span className="font-medium text-foreground">{data.total}</span>
          </div>
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => setPage(page - 1)}
              disabled={page <= 1 || isFetching}
            >
              <ChevronLeft className="h-4 w-4" />
              {t("common.previous")}
            </Button>
            <span className="px-2 tabular-nums">
              {page} / {totalPages}
            </span>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setPage(page + 1)}
              disabled={page >= totalPages || isFetching}
            >
              {t("common.next")}
              <ChevronRight className="h-4 w-4" />
            </Button>
          </div>
        </div>
      )}

      <DayDetailDialog day={detailDay} onClose={() => setDetailDay(null)} />
      {mapDay && (
        <Suspense fallback={null}>
          <SuspiciousMapDialog day={mapDay} onClose={() => setMapDay(null)} />
        </Suspense>
      )}
      <PromptDialog
        open={!!redDay}
        title={t("attendanceSuspicious.redTitle")}
        description={
          redDay
            ? t("attendanceSuspicious.redDesc", {
                name: redDay.student_full_name ?? "—",
                date: redDay.date,
                flags: redDay.flags.map(flagLabel).join(", "),
              })
            : undefined
        }
        label={t("attendanceDayDetailDialog.rejectReason")}
        placeholder={t("attendanceSuspicious.redPlaceholder")}
        confirmText={t("attendanceDayDetailDialog.toRed")}
        variant="destructive"
        minLength={3}
        maxLength={2000}
        isPending={reject.isPending}
        onConfirm={async (reason) => {
          if (!redDay) return;
          try {
            await reject.mutateAsync({ id: redDay.id, data: { note: reason } });
            toast.success(t("attendanceDayDetailDialog.markedRedToast"));
            setRedDay(null);
          } catch (e) {
            toast.error(describeRequestError(e, t));
          }
        }}
        onClose={() => setRedDay(null)}
      />
    </div>
  );
}
