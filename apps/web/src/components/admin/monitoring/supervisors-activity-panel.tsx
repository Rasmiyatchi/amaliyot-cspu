import type { TFunction } from "i18next";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  BellRing,
  FileSpreadsheet,
  Loader2,
  Search,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { toast } from "sonner";

import {
  MonitoringFiltersBar,
  MonitoringScopeNote,
} from "@/components/admin/monitoring/monitoring-filters-bar";
import { percentTone } from "@/components/admin/monitoring/percent-tone";
import {
  useAdminPermission,
  type MonitoringFiltersState,
} from "@/components/admin/monitoring/use-monitoring-filters";
import { formatTashkentDate } from "@/components/attendance/attendance-date-utils";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useDebounce } from "@/hooks/use-debounce";
import { dateLocale } from "@/i18n";
import {
  downloadMonitoringExcel,
  useMonitoringSupervisors,
  useRemindSupervisors,
  type MonitoringSupervisorRow,
  type MonitoringSupervisors,
  type ReminderSkipReason,
  type SupervisorLoad,
  type SupervisorSort,
  type SupervisorStatus,
} from "@/lib/api/monitoring";
import type { UUID } from "@/lib/api/types";
import { pendingReviewsHref, reviewDurationParts } from "@/lib/monitoring-filters";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 25;
const ALL = "__all__";
const STATUSES: SupervisorStatus[] = ["inactive", "slow", "active"];

const STATUS_TONE: Record<SupervisorStatus, string> = {
  active: "border-success/30 bg-success/10 text-success",
  slow: "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-400",
  inactive: "border-destructive/30 bg-destructive/10 text-destructive",
};

type TableState = {
  status?: SupervisorStatus;
  load?: SupervisorLoad;
  sort: SupervisorSort;
  dir: "asc" | "desc";
  page: number;
};

const DEFAULT_TABLE: TableState = { sort: "status", dir: "asc", page: 1 };

/**
 * Monitoring → Rahbarlar faolligi (TZ «Monitoring kengaytirish» 3.2, 2026-12-20).
 * Faqat o'qish; yagona yozuvchi amal — «Eslatma yuborish» (bildirishnoma, kuniga bir marta).
 */
export function SupervisorsActivityPanel({
  state,
  enabled,
}: {
  state: MonitoringFiltersState;
  enabled: boolean;
}) {
  const { t } = useTranslation();
  const { filters, activeYearId, facultyLocked } = state;
  const canPractice = useAdminPermission("practice");
  const canSupervisors = useAdminPermission("supervisors");

  const [searchInput, setSearchInput] = useState("");
  const q = useDebounce(searchInput.trim(), 300);
  const [table, setTable] = useState<TableState>(DEFAULT_TABLE);
  const { data, isPending, isFetching, error } = useMonitoringSupervisors(
    filters,
    { ...table, q: q || undefined, pageSize: PAGE_SIZE },
    enabled,
  );

  // Tanlov filtrlarga bog'langan: filtr o'zgarsa tanlov bo'shaydi (effektsiz)
  const filterKey = JSON.stringify(filters);
  const [selection, setSelection] = useState<{ key: string; rows: Map<UUID, string> }>({
    key: filterKey,
    rows: new Map(),
  });
  const selected = selection.key === filterKey ? selection.rows : new Map<UUID, string>();
  const setSelected = (rows: Map<UUID, string>) => setSelection({ key: filterKey, rows });
  const [confirmOpen, setConfirmOpen] = useState(false);
  const remind = useRemindSupervisors(filters);
  const [downloading, setDownloading] = useState(false);

  const patchTable = (patch: Partial<TableState>) =>
    setTable((prev) => ({ ...prev, page: 1, ...patch }));

  const toggle = (row: MonitoringSupervisorRow) => {
    const next = new Map(selected);
    if (next.has(row.supervisor_id)) next.delete(row.supervisor_id);
    else next.set(row.supervisor_id, row.full_name);
    setSelected(next);
  };
  const remindable = (r: MonitoringSupervisorRow) => r.pending + r.pending_final_reports > 0;
  const pageRows = data?.items ?? [];
  const pageSelectable = pageRows.filter(remindable);
  const allPageSelected =
    pageSelectable.length > 0 && pageSelectable.every((r) => selected.has(r.supervisor_id));
  const togglePage = () => {
    const next = new Map(selected);
    for (const r of pageSelectable) {
      if (allPageSelected) next.delete(r.supervisor_id);
      else next.set(r.supervisor_id, r.full_name);
    }
    setSelected(next);
  };
  const selectLagging = () => {
    const next = new Map(selected);
    for (const r of pageRows) {
      if (r.status !== "active" && remindable(r)) next.set(r.supervisor_id, r.full_name);
    }
    setSelected(next);
  };

  const handleRemind = () => {
    remind.mutate([...selected.keys()], {
      onSuccess: (res) => {
        setConfirmOpen(false);
        setSelected(new Map());
        if (res.sent.length > 0) {
          toast.success(t("monitoringCenter.supervisors.remind.sent", { count: res.sent.length }));
        }
        if (res.skipped.length > 0) {
          const counts = res.skipped.reduce<Partial<Record<ReminderSkipReason, number>>>(
            (acc, s) => ({ ...acc, [s.reason]: (acc[s.reason] ?? 0) + 1 }),
            {},
          );
          const parts = Object.entries(counts).map(([reason, n]) =>
            t(`monitoringCenter.supervisors.remind.skip.${reason}`, { count: n }),
          );
          toast.info(t("monitoringCenter.supervisors.remind.skipped", { list: parts.join("; ") }));
        }
      },
      onError: (e) => toast.error(e instanceof Error ? e.message : t("common.error")),
    });
  };

  const handleExcel = async () => {
    setDownloading(true);
    try {
      await downloadMonitoringExcel("supervisors", filters);
      toast.success(
        t("excelReports.downloaded", { name: t("monitoringCenter.supervisors.title") }),
      );
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("excelReports.downloadError"));
    } finally {
      setDownloading(false);
    }
  };

  const selectedNames = [...selected.values()];

  return (
    <div className="space-y-4">
      <MonitoringFiltersBar state={state} fetching={isFetching} />

      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error.message}</AlertDescription>
        </Alert>
      )}
      {isPending && !data && !error && (
        <div className="flex justify-center py-10">
          <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
        </div>
      )}

      {data && (
        <>
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle className="text-base font-bold">
                    {t("monitoringCenter.supervisors.title")}
                  </CardTitle>
                  <CardDescription className="text-xs">
                    {t("monitoringCenter.supervisors.description")}
                  </CardDescription>
                </div>
                <div className="flex flex-wrap gap-2">
                  {canSupervisors && (
                    <Button asChild variant="outline" size="sm" className="text-xs">
                      <Link to="/admin/supervisors">{t("adminMonitoring.supervisors.list")}</Link>
                    </Button>
                  )}
                  <Button
                    variant="outline"
                    size="sm"
                    className="gap-1.5 text-xs"
                    onClick={handleExcel}
                    disabled={downloading}
                  >
                    {downloading ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <FileSpreadsheet className="h-3.5 w-3.5" />
                    )}
                    {t("monitoringCenter.excel")}
                  </Button>
                </div>
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              <SupervisorCards
                data={data}
                onReset={() => patchTable({ status: undefined, load: undefined })}
                onLoad={(load) => patchTable({ load, status: undefined })}
                onSort={(sort) => patchTable({ sort, dir: "desc" })}
              />
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="text-muted-foreground">
                  {t("monitoringCenter.supervisors.statusLabel")}
                </span>
                {STATUSES.map((s) => (
                  <button
                    key={s}
                    type="button"
                    onClick={() => patchTable({ status: table.status === s ? undefined : s })}
                    className={cn(
                      "rounded-full border px-2.5 py-1 font-semibold tabular-nums transition-opacity hover:opacity-80",
                      STATUS_TONE[s],
                      table.status === s && "ring-2 ring-ring ring-offset-1 ring-offset-background",
                    )}
                    aria-pressed={table.status === s}
                  >
                    {t(`monitoringCenter.supervisors.status.${s}`)}: {data.statuses[s]}
                  </button>
                ))}
              </div>
              <p className="text-[11px] leading-relaxed text-muted-foreground">
                {t("monitoringCenter.supervisors.statusRule", {
                  active: data.thresholds.active_days,
                  inactive: data.thresholds.inactive_days,
                  slowFrom: data.thresholds.active_days + 1,
                  inactiveFrom: data.thresholds.inactive_days + 1,
                })}
              </p>
              <MonitoringScopeNote summary={data.filters_summary} />
            </CardContent>
          </Card>

          <LoadCard
            data={data}
            active={table.load}
            onPick={(load) => patchTable({ load: table.load === load ? undefined : load })}
          />

          <Card>
            <CardHeader className="pb-3">
              <div className="flex flex-wrap items-center gap-2">
                <CardTitle className="mr-auto text-sm font-bold">
                  {t("monitoringCenter.supervisors.table.title", { count: data.total })}
                </CardTitle>
                <div className="relative w-full sm:w-[240px]">
                  <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
                  <Input
                    type="search"
                    value={searchInput}
                    onChange={(e) => {
                      setSearchInput(e.target.value);
                      setTable((prev) => ({ ...prev, page: 1 }));
                    }}
                    placeholder={t("monitoringCenter.supervisors.table.search")}
                    aria-label={t("monitoringCenter.supervisors.table.search")}
                    className="pl-8"
                  />
                </div>
                <Select
                  value={table.status ?? ALL}
                  onValueChange={(v) =>
                    patchTable({ status: v === ALL ? undefined : (v as SupervisorStatus) })
                  }
                >
                  <SelectTrigger
                    className="w-full sm:w-[160px]"
                    aria-label={t("monitoringCenter.supervisors.statusLabel")}
                  >
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value={ALL}>
                      {t("monitoringCenter.supervisors.allStatuses")}
                    </SelectItem>
                    {STATUSES.map((s) => (
                      <SelectItem key={s} value={s}>
                        {t(`monitoringCenter.supervisors.status.${s}`)}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                {table.load && (
                  <Button
                    variant="ghost"
                    size="sm"
                    className="text-xs"
                    onClick={() => patchTable({ load: undefined })}
                  >
                    {t("monitoringCenter.supervisors.load.clear", {
                      label: loadLabel(table.load, data, t),
                    })}
                  </Button>
                )}
              </div>
              {canSupervisors && (
                <div className="flex flex-wrap items-center gap-2 pt-2">
                  <Button
                    size="sm"
                    className="gap-1.5 text-xs"
                    disabled={selected.size === 0 || remind.isPending}
                    onClick={() => setConfirmOpen(true)}
                  >
                    <BellRing className="h-3.5 w-3.5" />
                    {t("monitoringCenter.supervisors.remind.button", { count: selected.size })}
                  </Button>
                  <Button variant="outline" size="sm" className="text-xs" onClick={selectLagging}>
                    {t("monitoringCenter.supervisors.remind.selectLagging")}
                  </Button>
                  {selected.size > 0 && (
                    <Button
                      variant="ghost"
                      size="sm"
                      className="text-xs"
                      onClick={() => setSelected(new Map())}
                    >
                      {t("monitoringCenter.supervisors.remind.clearSelection")}
                    </Button>
                  )}
                  <span className="text-[11px] text-muted-foreground">
                    {t("monitoringCenter.supervisors.remind.hint")}
                  </span>
                </div>
              )}
            </CardHeader>
            <CardContent>
              <SupervisorsTable
                data={data}
                table={table}
                onSort={(sort) =>
                  setTable((prev) => ({
                    ...prev,
                    page: 1,
                    sort,
                    dir: prev.sort === sort && prev.dir === "desc" ? "asc" : "desc",
                  }))
                }
                selectable={canSupervisors}
                selected={selected}
                onToggle={toggle}
                allPageSelected={allPageSelected}
                onTogglePage={togglePage}
                remindable={remindable}
                pendingHref={(row) =>
                  canPractice
                    ? pendingReviewsHref(filters, {
                        kind: "tasks",
                        activeYearId,
                        facultyLocked,
                        supervisorId: row.supervisor_id,
                      })
                    : undefined
                }
              />
              {data.total > PAGE_SIZE && (
                <div className="flex items-center justify-end gap-2 pt-3 text-xs text-muted-foreground">
                  <span>
                    {t("monitoringCenter.items.page", {
                      page: table.page,
                      pages: Math.ceil(data.total / PAGE_SIZE),
                    })}
                  </span>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={table.page <= 1}
                    onClick={() => setTable((prev) => ({ ...prev, page: prev.page - 1 }))}
                  >
                    {t("monitoringCenter.items.prev")}
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={table.page >= Math.ceil(data.total / PAGE_SIZE)}
                    onClick={() => setTable((prev) => ({ ...prev, page: prev.page + 1 }))}
                  >
                    {t("monitoringCenter.items.next")}
                  </Button>
                </div>
              )}
            </CardContent>
          </Card>
        </>
      )}

      <ConfirmDialog
        open={confirmOpen}
        title={t("monitoringCenter.supervisors.remind.confirmTitle", { count: selected.size })}
        description={
          <span className="block space-y-2">
            <span className="block">{t("monitoringCenter.supervisors.remind.confirmText")}</span>
            <span className="block rounded-md bg-muted px-3 py-2 text-xs italic text-foreground">
              {t("monitoringCenter.supervisors.remind.preview")}
            </span>
            <span className="block text-xs">
              {selectedNames.slice(0, 8).join(", ")}
              {selectedNames.length > 8 &&
                ` ${t("monitoringCenter.supervisors.remind.andMore", { count: selectedNames.length - 8 })}`}
            </span>
          </span>
        }
        confirmText={t("monitoringCenter.supervisors.remind.confirm")}
        isPending={remind.isPending}
        onConfirm={handleRemind}
        onClose={() => setConfirmOpen(false)}
      />
    </div>
  );
}

function loadLabel(load: SupervisorLoad, data: MonitoringSupervisors, t: TFunction): string {
  if (load === "with") return t("monitoringCenter.supervisors.cards.with_students");
  const b = data.load_buckets.find((x) => x.key === load);
  if (!b) return load;
  if (b.max === null) return t("monitoringCenter.supervisors.load.open", { min: b.min });
  if (b.min === b.max) return t("monitoringCenter.supervisors.load.exact", { n: b.min });
  return t("monitoringCenter.supervisors.load.range", { min: b.min, max: b.max });
}

function DurationText({ hours }: { hours: number | null }) {
  const { t } = useTranslation();
  if (hours === null) return <>—</>;
  const { n, unit } = reviewDurationParts(hours);
  return <>{t(`monitoringCenter.supervisors.duration.${unit}`, { n })}</>;
}

function SupervisorCards({
  data,
  onReset,
  onLoad,
  onSort,
}: {
  data: MonitoringSupervisors;
  onReset: () => void;
  onLoad: (load: SupervisorLoad) => void;
  onSort: (sort: SupervisorSort) => void;
}) {
  const { t } = useTranslation();
  const c = data.cards;
  const tiles: {
    key: string;
    value: ReactNode;
    hint?: string;
    onClick: () => void;
    tone?: string;
  }[] = [
    { key: "supervisors", value: c.supervisors, onClick: onReset },
    { key: "with_students", value: c.with_students, onClick: () => onLoad("with") },
    {
      key: "without_students",
      value: c.without_students,
      onClick: () => onLoad("0"),
      tone: c.without_students > 0 ? "text-amber-600 dark:text-amber-400" : undefined,
    },
    {
      key: "avg_load",
      value: c.avg_load ?? "—",
      hint: t("monitoringCenter.supervisors.cards.avgLoadHint"),
      onClick: () => onSort("students"),
    },
    {
      key: "avg_review",
      value: <DurationText hours={c.avg_review_hours} />,
      hint: t("monitoringCenter.supervisors.cards.avgReviewHint", {
        days: data.thresholds.review_window_days,
        count: c.reviewed_30d,
      }),
      onClick: () => onSort("review"),
    },
  ];
  return (
    <div className="grid gap-3 sm:grid-cols-3 xl:grid-cols-5">
      {tiles.map((tile) => (
        <button
          key={tile.key}
          type="button"
          onClick={tile.onClick}
          title={t("monitoringCenter.openList")}
          className="rounded-lg border border-border p-3 text-left transition-colors hover:border-primary/50 hover:bg-muted/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <div className="text-xs font-medium text-muted-foreground">
            {t(`monitoringCenter.supervisors.cards.${tile.key}`)}
          </div>
          <div className={cn("mt-1 text-2xl font-black tabular-nums text-foreground", tile.tone)}>
            {tile.value}
          </div>
          {tile.hint && <div className="text-[11px] text-muted-foreground">{tile.hint}</div>}
        </button>
      ))}
    </div>
  );
}

function LoadCard({
  data,
  active,
  onPick,
}: {
  data: MonitoringSupervisors;
  active?: SupervisorLoad;
  onPick: (load: SupervisorLoad) => void;
}) {
  const { t } = useTranslation();
  const max = Math.max(1, ...data.load_buckets.map((b) => b.count));
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-bold">
          {t("monitoringCenter.supervisors.load.title")}
        </CardTitle>
        <CardDescription className="text-xs">
          {t("monitoringCenter.supervisors.load.description")}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="grid gap-x-6 gap-y-2.5 md:grid-cols-2">
          {data.load_buckets.map((b) => (
            <li key={b.key}>
              <button
                type="button"
                onClick={() => onPick(b.key)}
                className={cn(
                  "group w-full rounded-sm text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  active === b.key && "ring-2 ring-ring ring-offset-2 ring-offset-background",
                )}
                aria-pressed={active === b.key}
                title={t("monitoringCenter.openList")}
              >
                <div className="flex items-baseline justify-between gap-2 text-xs">
                  <span className="font-medium text-foreground">{loadLabel(b.key, data, t)}</span>
                  <span className="font-bold tabular-nums text-foreground">{b.count}</span>
                </div>
                <div className="mt-1 h-2.5 rounded-sm bg-muted">
                  <div
                    className={cn(
                      "h-2.5 rounded-sm transition-opacity group-hover:opacity-80",
                      b.key === "0" ? "bg-muted-foreground/50" : "bg-primary",
                    )}
                    style={{ width: `${(b.count / max) * 100}%` }}
                  />
                </div>
              </button>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}

function SortHead({
  label,
  sortKey,
  table,
  onSort,
  className,
}: {
  label: string;
  sortKey: SupervisorSort;
  table: TableState;
  onSort: (sort: SupervisorSort) => void;
  className?: string;
}) {
  const activeSort = table.sort === sortKey;
  const Icon = !activeSort ? ArrowUpDown : table.dir === "desc" ? ArrowDown : ArrowUp;
  return (
    <TableHead
      className={className}
      aria-sort={activeSort ? (table.dir === "desc" ? "descending" : "ascending") : "none"}
    >
      <button
        type="button"
        onClick={() => onSort(sortKey)}
        className="inline-flex items-center gap-1 whitespace-nowrap hover:text-foreground"
      >
        {label}
        <Icon className={cn("h-3 w-3", !activeSort && "opacity-40")} />
      </button>
    </TableHead>
  );
}

function SupervisorsTable({
  data,
  table,
  onSort,
  selectable,
  selected,
  onToggle,
  allPageSelected,
  onTogglePage,
  remindable,
  pendingHref,
}: {
  data: MonitoringSupervisors;
  table: TableState;
  onSort: (sort: SupervisorSort) => void;
  selectable: boolean;
  selected: Map<UUID, string>;
  onToggle: (row: MonitoringSupervisorRow) => void;
  allPageSelected: boolean;
  onTogglePage: () => void;
  remindable: (row: MonitoringSupervisorRow) => boolean;
  pendingHref: (row: MonitoringSupervisorRow) => string | undefined;
}) {
  const { t } = useTranslation();
  const locale = dateLocale();
  const inactiveDays = data.thresholds.inactive_days;
  if (data.items.length === 0) {
    return (
      <p className="py-6 text-center text-sm text-muted-foreground">
        {t("monitoringCenter.supervisors.table.empty")}
      </p>
    );
  }
  const head = (label: string, key: SupervisorSort, className?: string) => (
    <SortHead label={label} sortKey={key} table={table} onSort={onSort} className={className} />
  );
  return (
    <div className="overflow-x-auto rounded-md border border-border">
      <Table>
        <TableHeader>
          <TableRow>
            {selectable && (
              <TableHead className="w-8">
                <input
                  type="checkbox"
                  className="h-4 w-4"
                  checked={allPageSelected}
                  onChange={onTogglePage}
                  aria-label={t("monitoringCenter.supervisors.table.selectPage")}
                />
              </TableHead>
            )}
            {head(t("monitoringCenter.supervisors.table.name"), "name")}
            {head(t("monitoringCenter.supervisors.table.students"), "students", "text-right")}
            {head(t("monitoringCenter.supervisors.table.pending"), "pending", "text-right")}
            {head(t("monitoringCenter.supervisors.table.oldest"), "oldest", "text-right")}
            {head(t("monitoringCenter.supervisors.table.review"), "review", "text-right")}
            {head(t("monitoringCenter.supervisors.table.lastSeen"), "last_seen")}
            {head(t("monitoringCenter.supervisors.table.attendance"), "attendance", "text-right")}
            {head(
              t("monitoringCenter.supervisors.table.finalReports"),
              "final_reports",
              "text-right",
            )}
            {head(t("monitoringCenter.supervisors.table.status"), "status")}
          </TableRow>
        </TableHeader>
        <TableBody>
          {data.items.map((r) => {
            const href = r.pending > 0 ? pendingHref(r) : undefined;
            const over = r.capacity !== null && r.capacity > 0 && r.students > r.capacity;
            return (
              <TableRow
                key={r.supervisor_id}
                data-state={selected.has(r.supervisor_id) ? "selected" : undefined}
              >
                {selectable && (
                  <TableCell>
                    <input
                      type="checkbox"
                      className="h-4 w-4"
                      checked={selected.has(r.supervisor_id)}
                      disabled={!remindable(r)}
                      onChange={() => onToggle(r)}
                      aria-label={t("monitoringCenter.supervisors.table.select", {
                        name: r.full_name,
                      })}
                      title={
                        remindable(r)
                          ? undefined
                          : t("monitoringCenter.supervisors.table.nothingToRemind")
                      }
                    />
                  </TableCell>
                )}
                <TableCell className="min-w-[200px] text-xs">
                  <div className="font-medium text-foreground">{r.full_name}</div>
                  <div className="text-muted-foreground">
                    {[r.faculty_name, r.department_name].filter(Boolean).join(" · ") || "—"}
                  </div>
                </TableCell>
                <TableCell className="whitespace-nowrap text-right text-xs tabular-nums">
                  <span className={cn(over && "font-semibold text-destructive")}>{r.students}</span>
                  <span className="text-muted-foreground"> / {r.capacity ?? "—"}</span>
                </TableCell>
                <TableCell
                  className="text-right text-xs tabular-nums"
                  title={t("monitoringCenter.supervisors.table.pendingBreakdown", {
                    tasks: r.pending_tasks,
                    journals: r.pending_journals,
                    analyses: r.pending_analyses,
                  })}
                >
                  {href ? (
                    <Link to={href} className="font-semibold hover:text-primary hover:underline">
                      {r.pending}
                    </Link>
                  ) : (
                    r.pending
                  )}
                </TableCell>
                <TableCell
                  className={cn(
                    "text-right text-xs tabular-nums",
                    r.oldest_days !== null &&
                      r.oldest_days > inactiveDays &&
                      "font-semibold text-destructive",
                  )}
                >
                  {r.oldest_days ?? "—"}
                </TableCell>
                <TableCell className="whitespace-nowrap text-right text-xs tabular-nums">
                  <DurationText hours={r.avg_review_hours} />
                </TableCell>
                <TableCell className="whitespace-nowrap text-xs">
                  {r.last_seen_at ? (
                    <>
                      <div className="tabular-nums">
                        {formatTashkentDate(r.last_seen_at, locale)}
                      </div>
                      <div
                        className={cn(
                          "text-[11px] text-muted-foreground",
                          r.seen_days !== null && r.seen_days > inactiveDays && "text-destructive",
                        )}
                      >
                        {r.seen_days === 0
                          ? t("monitoringCenter.supervisors.table.today")
                          : t("monitoringCenter.supervisors.table.daysAgo", {
                              count: r.seen_days ?? 0,
                            })}
                      </div>
                    </>
                  ) : (
                    <span className="text-muted-foreground">
                      {t("monitoringCenter.supervisors.table.never")}
                    </span>
                  )}
                </TableCell>
                <TableCell
                  className={cn(
                    "text-right text-xs tabular-nums",
                    percentTone(r.attendance_percent),
                  )}
                >
                  {r.attendance_percent !== null ? `${r.attendance_percent}%` : "—"}
                </TableCell>
                <TableCell className="text-right text-xs tabular-nums">
                  {r.pending_final_reports}
                </TableCell>
                <TableCell className="text-xs">
                  <Badge variant="outline" className={cn("font-semibold", STATUS_TONE[r.status])}>
                    {t(`monitoringCenter.supervisors.status.${r.status}`)}
                  </Badge>
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </div>
  );
}
