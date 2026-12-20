import {
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  ExternalLink,
  FileSpreadsheet,
  Loader2,
  MapPinOff,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { toast } from "sonner";

import {
  MonitoringFiltersBar,
  MonitoringScopeNote,
} from "@/components/admin/monitoring/monitoring-filters-bar";
import {
  ObjectItemsDialog,
  type ObjectItemsTarget,
} from "@/components/admin/monitoring/object-items-dialog";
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
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { dateLocale } from "@/i18n";
import {
  downloadMonitoringExcel,
  NOT_SPECIFIED,
  useMonitoringObjects,
  type MonitoringObjects,
  type MonitoringRegionCounts,
  type ObjectItemKey,
  type OccupancyKey,
  type RequisiteField,
} from "@/lib/api/monitoring";
import type { OrganizationKind } from "@/lib/api/types";
import {
  contractsHref,
  objectsCatalogHref,
  ORGANIZATION_ISSUES,
  type OrganizationIssue,
} from "@/lib/monitoring-filters";
import { cn } from "@/lib/utils";

const OCCUPANCY_BAR: Record<OccupancyKey, string> = {
  empty: "bg-muted-foreground/40",
  p1_49: "bg-primary/50",
  p50_79: "bg-primary",
  p80_99: "bg-amber-500",
  full: "bg-destructive",
  unset: "bg-muted-foreground/25",
};

type OpenList = (target: ObjectItemsTarget) => void;

/**
 * Monitoring → Obyektlar holati (TZ «Monitoring kengaytirish» 3.3, 2026-12-20). Faqat o'qish.
 * Har son ro'yxatni ochadi; sifat bandlarida «Tuzatish» — katalog shu muammo bilan filtrlanadi.
 */
export function ObjectsStatusPanel({
  state,
  enabled,
}: {
  state: MonitoringFiltersState;
  enabled: boolean;
}) {
  const { t } = useTranslation();
  const { filters } = state;
  const canCatalog = useAdminPermission("partners");
  const canContracts = useAdminPermission("contracts");
  const { data, isPending, isFetching, error } = useMonitoringObjects(filters, enabled);
  const [target, setTarget] = useState<ObjectItemsTarget | null>(null);
  const [downloading, setDownloading] = useState(false);

  const handleExcel = async () => {
    setDownloading(true);
    try {
      await downloadMonitoringExcel("objects", filters);
      toast.success(t("excelReports.downloaded", { name: t("monitoringCenter.objects.title") }));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("excelReports.downloadError"));
    } finally {
      setDownloading(false);
    }
  };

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
                    {t("monitoringCenter.objects.title")}
                  </CardTitle>
                  <CardDescription className="text-xs">
                    {t("monitoringCenter.objects.description")}
                  </CardDescription>
                </div>
                <div className="flex flex-wrap gap-2">
                  {canCatalog && (
                    <Button asChild variant="outline" size="sm" className="text-xs">
                      <Link to={objectsCatalogHref()}>{t("adminMonitoring.objects.catalog")}</Link>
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
              <ObjectCards data={data} canCatalog={canCatalog} onOpen={setTarget} />
              <MonitoringScopeNote summary={data.filters_summary} />
            </CardContent>
          </Card>

          <div className="grid gap-4 lg:grid-cols-2">
            <OccupancyCard data={data} onOpen={setTarget} />
            <QualityCard data={data} canCatalog={canCatalog} onOpen={setTarget} />
          </div>

          <LowAttendanceCard data={data} canCatalog={canCatalog} onOpen={setTarget} />

          <RegionsCard data={data} onOpen={setTarget} />

          <div className="grid gap-4 lg:grid-cols-2">
            <KindsCard data={data} onOpen={setTarget} />
            <ContractsCard data={data} canContracts={canContracts} />
          </div>
        </>
      )}

      <ObjectItemsDialog
        target={target}
        filters={filters}
        largeRadius={data?.thresholds.large_radius_m ?? 300}
        canCatalog={canCatalog}
        onClose={() => setTarget(null)}
      />
    </div>
  );
}

/** Bosiladigan son (ro'yxatni ochadi); 0 bo'lsa ham ochiladi — bo'sh ro'yxat ham javob. */
function CountButton({
  value,
  onClick,
  className,
  label,
}: {
  value: ReactNode;
  onClick: () => void;
  className?: string;
  label: string;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={label}
      aria-label={label}
      className={cn(
        "rounded-sm font-semibold tabular-nums underline-offset-2 hover:text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
        className,
      )}
    >
      {value}
    </button>
  );
}

function ObjectCards({
  data,
  canCatalog,
  onOpen,
}: {
  data: MonitoringObjects;
  canCatalog: boolean;
  onOpen: OpenList;
}) {
  const { t } = useTranslation();
  const c = data.cards;
  const tiles: {
    key: "organizations" | "with_students" | "empty" | "full";
    list: ObjectItemKey;
    value: number;
    hint?: string;
    tone?: string;
  }[] = [
    { key: "organizations", list: "all", value: c.organizations },
    {
      key: "with_students",
      list: "with_students",
      value: c.with_students,
      hint: t("monitoringCenter.objects.cards.studentsHint", { count: c.students }),
    },
    { key: "empty", list: "empty", value: c.empty },
    {
      key: "full",
      list: "full",
      value: c.full,
      tone: c.full > 0 ? "text-destructive" : undefined,
    },
  ];
  const tileClass =
    "rounded-lg border border-border p-3 text-left transition-colors hover:border-primary/50 hover:bg-muted/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";
  const areas = (
    <>
      <div className="text-xs font-medium text-muted-foreground">
        {t("monitoringCenter.objects.cards.areas")}
      </div>
      <div className="mt-1 text-2xl font-black tabular-nums text-foreground">{c.areas}</div>
      <div className="text-[11px] text-muted-foreground">
        {t("monitoringCenter.objects.cards.areasHint", { count: c.areas_with_students })}
      </div>
    </>
  );
  return (
    <div className="grid gap-3 sm:grid-cols-3 xl:grid-cols-5">
      {tiles.map((tile) => {
        const label = t(`monitoringCenter.objects.cards.${tile.key}`);
        return (
          <button
            key={tile.key}
            type="button"
            onClick={() => onOpen({ title: label, key: tile.list })}
            title={t("monitoringCenter.openList")}
            className={tileClass}
          >
            <div className="text-xs font-medium text-muted-foreground">{label}</div>
            <div className={cn("mt-1 text-2xl font-black tabular-nums text-foreground", tile.tone)}>
              {tile.value}
            </div>
            {tile.hint && <div className="text-[11px] text-muted-foreground">{tile.hint}</div>}
          </button>
        );
      })}
      {/* Hududlar katalogda (alohida tab) — ruxsat bo'lsa o'sha yerga */}
      {canCatalog ? (
        <Link
          to={objectsCatalogHref({ tab: "areas" })}
          title={t("monitoringCenter.openList")}
          className={tileClass}
        >
          {areas}
        </Link>
      ) : (
        <div className="rounded-lg border border-border p-3">{areas}</div>
      )}
    </div>
  );
}

function OccupancyCard({ data, onOpen }: { data: MonitoringObjects; onOpen: OpenList }) {
  const { t } = useTranslation();
  const max = Math.max(1, ...data.occupancy.map((o) => o.count));
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-bold">
          {t("monitoringCenter.objects.occupancy.title")}
        </CardTitle>
        <CardDescription className="text-xs">
          {t("monitoringCenter.objects.occupancy.description")}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="space-y-2.5">
          {data.occupancy.map((o) => {
            const label = t(`monitoringCenter.objects.occupancy.${o.key}`);
            return (
              <li key={o.key}>
                <button
                  type="button"
                  onClick={() =>
                    onOpen({
                      title: `${t("monitoringCenter.objects.occupancy.title")}: ${label}`,
                      key: o.key,
                    })
                  }
                  title={t("monitoringCenter.openList")}
                  className="group w-full rounded-sm text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <div className="flex items-baseline justify-between gap-2 text-xs">
                    <span className="font-medium text-foreground">{label}</span>
                    <span className="font-bold tabular-nums text-foreground">{o.count}</span>
                  </div>
                  <div className="mt-1 h-2.5 rounded-sm bg-muted">
                    <div
                      className={cn(
                        "h-2.5 rounded-sm transition-opacity group-hover:opacity-80",
                        OCCUPANCY_BAR[o.key],
                      )}
                      style={{ width: `${(o.count / max) * 100}%` }}
                    />
                  </div>
                </button>
              </li>
            );
          })}
        </ul>
      </CardContent>
    </Card>
  );
}

function QualityCard({
  data,
  canCatalog,
  onOpen,
}: {
  data: MonitoringObjects;
  canCatalog: boolean;
  onOpen: OpenList;
}) {
  const { t } = useTranslation();
  const q = data.quality;
  const m = data.thresholds.large_radius_m;
  const label = (issue: OrganizationIssue) => t(`monitoringCenter.objects.quality.${issue}`, { m });
  const hint = (issue: OrganizationIssue) =>
    t(`monitoringCenter.objects.quality.${issue}Hint`, { groups: q.duplicate_groups });
  const missing = (Object.entries(q.missing_requisites) as [RequisiteField, number][]).filter(
    ([, n]) => n > 0,
  );
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-bold">
          {t("monitoringCenter.objects.quality.title")}
        </CardTitle>
        <CardDescription className="text-xs">
          {t("monitoringCenter.objects.quality.description")}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="divide-y divide-border">
          {ORGANIZATION_ISSUES.map((issue) => {
            const n = q[issue];
            const critical = issue === "no_geo";
            const tone =
              n === 0
                ? "text-success"
                : critical
                  ? "text-destructive"
                  : "text-amber-600 dark:text-amber-400";
            return (
              <li key={issue} className="flex items-start gap-3 py-2.5 first:pt-0 last:pb-0">
                {critical ? (
                  <MapPinOff className={cn("mt-0.5 h-4 w-4 shrink-0", tone)} aria-hidden="true" />
                ) : (
                  <AlertTriangle
                    className={cn("mt-0.5 h-4 w-4 shrink-0", tone)}
                    aria-hidden="true"
                  />
                )}
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-baseline gap-x-2">
                    <span className="text-xs font-semibold text-foreground">{label(issue)}</span>
                    <CountButton
                      value={n}
                      className={cn("text-sm", tone)}
                      label={t("monitoringCenter.openList")}
                      onClick={() => onOpen({ title: label(issue), key: issue })}
                    />
                  </div>
                  <p className="text-[11px] leading-snug text-muted-foreground">{hint(issue)}</p>
                  {issue === "incomplete_requisites" && missing.length > 0 && (
                    <div className="mt-1 flex flex-wrap gap-1">
                      {missing.map(([field, count]) => (
                        <Badge key={field} variant="outline" className="text-[10px] font-medium">
                          {t("monitoringCenter.objects.quality.missingCount", {
                            field: t(`monitoringCenter.objects.requisites.${field}`),
                            count,
                          })}
                        </Badge>
                      ))}
                    </div>
                  )}
                </div>
                {canCatalog && n > 0 && (
                  <Button asChild variant="outline" size="sm" className="h-7 shrink-0 text-xs">
                    <Link to={objectsCatalogHref({ issue })}>
                      {t("monitoringCenter.objects.quality.fix")}
                    </Link>
                  </Button>
                )}
              </li>
            );
          })}
        </ul>
        <p className="mt-3 text-[11px] leading-snug text-muted-foreground">
          {t("monitoringCenter.objects.quality.scope")}
        </p>
      </CardContent>
    </Card>
  );
}

function LowAttendanceCard({
  data,
  canCatalog,
  onOpen,
}: {
  data: MonitoringObjects;
  canCatalog: boolean;
  onOpen: OpenList;
}) {
  const { t } = useTranslation();
  const title = t("monitoringCenter.objects.lowAttendance.title");
  return (
    <Card>
      <CardHeader className="pb-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="text-sm font-bold">{title}</CardTitle>
            <CardDescription className="text-xs">
              {t("monitoringCenter.objects.lowAttendance.description", {
                n: data.thresholds.min_attendance_students,
              })}
            </CardDescription>
          </div>
          {data.low_attendance_total > data.low_attendance.length && (
            <Button
              variant="outline"
              size="sm"
              className="text-xs"
              onClick={() => onOpen({ title, key: "low_attendance" })}
            >
              {t("monitoringCenter.objects.lowAttendance.all", {
                count: data.low_attendance_total,
              })}
            </Button>
          )}
        </div>
      </CardHeader>
      <CardContent>
        {data.low_attendance.length === 0 ? (
          <p className="py-4 text-center text-xs text-muted-foreground">
            {t("monitoringCenter.objects.lowAttendance.empty")}
          </p>
        ) : (
          <div className="overflow-x-auto rounded-md border border-border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("monitoringCenter.objects.items.organization")}</TableHead>
                  <TableHead className="text-right">
                    {t("monitoringCenter.objects.lowAttendance.students")}
                  </TableHead>
                  <TableHead className="text-right">
                    {t("monitoringCenter.objects.items.attendance")}
                  </TableHead>
                  {canCatalog && (
                    <TableHead className="w-10">
                      <span className="sr-only">
                        {t("monitoringCenter.objects.items.openCatalog")}
                      </span>
                    </TableHead>
                  )}
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.low_attendance.map((r) => (
                  <TableRow key={r.organization_id}>
                    <TableCell className="text-xs">
                      <div className="font-medium text-foreground">{r.name}</div>
                      <div className="text-muted-foreground">
                        {[r.region, r.district].filter(Boolean).join(" · ") || "—"}
                      </div>
                    </TableCell>
                    <TableCell className="text-right text-xs tabular-nums">
                      {r.attendance_students < r.students
                        ? t("monitoringCenter.objects.lowAttendance.counted", {
                            counted: r.attendance_students,
                            total: r.students,
                          })
                        : r.students}
                    </TableCell>
                    <TableCell
                      className={cn(
                        "text-right text-sm font-bold tabular-nums",
                        percentTone(r.attendance_percent),
                      )}
                    >
                      {r.attendance_percent}%
                    </TableCell>
                    {canCatalog && (
                      <TableCell>
                        <Button
                          asChild
                          variant="ghost"
                          size="icon"
                          className="h-8 w-8"
                          title={t("monitoringCenter.objects.items.openCatalog")}
                        >
                          <Link
                            to={objectsCatalogHref({ search: r.name })}
                            aria-label={t("monitoringCenter.objects.items.openCatalog")}
                          >
                            <ExternalLink className="h-3.5 w-3.5" />
                          </Link>
                        </Button>
                      </TableCell>
                    )}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function RegionsCard({ data, onOpen }: { data: MonitoringObjects; onOpen: OpenList }) {
  const { t } = useTranslation();
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(new Set());
  const notSpecified = t("monitoringCenter.objects.regions.notSpecified");
  const toggle = (region: string) => {
    const next = new Set(expanded);
    if (next.has(region)) next.delete(region);
    else next.add(region);
    setExpanded(next);
  };

  const counts = (
    node: MonitoringRegionCounts,
    place: string,
    query: { region: string; district?: string },
  ) => {
    const cell = (key: ObjectItemKey, value: number, column: string, className?: string) => (
      <TableCell className={cn("text-right text-xs", className)}>
        <CountButton
          value={value}
          label={t("monitoringCenter.openList")}
          onClick={() => onOpen({ title: `${place} — ${column}`, key, ...query })}
        />
      </TableCell>
    );
    return (
      <>
        {cell("all", node.organizations, t("monitoringCenter.objects.regions.organizations"))}
        {cell("with_students", node.students, t("monitoringCenter.objects.regions.withStudents"))}
        {cell(
          "empty",
          node.empty,
          t("monitoringCenter.objects.regions.empty"),
          node.empty > 0 ? "text-amber-600 dark:text-amber-400" : undefined,
        )}
      </>
    );
  };

  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-bold">
          {t("monitoringCenter.objects.regions.title")}
        </CardTitle>
        <CardDescription className="text-xs">
          {t("monitoringCenter.objects.regions.description")}
        </CardDescription>
      </CardHeader>
      <CardContent>
        {data.regions.length === 0 ? (
          <p className="py-4 text-center text-xs text-muted-foreground">
            {t("monitoringCenter.items.empty")}
          </p>
        ) : (
          <div className="overflow-x-auto rounded-md border border-border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("monitoringCenter.objects.regions.region")}</TableHead>
                  <TableHead className="text-right">
                    {t("monitoringCenter.objects.regions.organizations")}
                  </TableHead>
                  <TableHead className="text-right">
                    {t("monitoringCenter.objects.regions.students")}
                  </TableHead>
                  <TableHead className="text-right">
                    {t("monitoringCenter.objects.regions.empty")}
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.regions.map((reg) => {
                  const regionLabel = reg.region || notSpecified;
                  const regionQuery = reg.region || NOT_SPECIFIED;
                  const open = expanded.has(reg.region);
                  return [
                    <TableRow key={`r:${reg.region}`} className="bg-muted/20">
                      <TableCell className="text-xs">
                        <button
                          type="button"
                          onClick={() => toggle(reg.region)}
                          aria-expanded={open}
                          className="inline-flex items-center gap-1 rounded-sm font-semibold text-foreground hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                        >
                          {open ? (
                            <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                          ) : (
                            <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
                          )}
                          {regionLabel}
                          <span className="font-normal text-muted-foreground">
                            {t("monitoringCenter.objects.regions.districtsCount", {
                              count: reg.districts.length,
                            })}
                          </span>
                        </button>
                      </TableCell>
                      {counts(reg, regionLabel, { region: regionQuery })}
                    </TableRow>,
                    ...(open
                      ? reg.districts.map((d) => {
                          const districtLabel = d.district ?? notSpecified;
                          return (
                            <TableRow key={`d:${reg.region}:${d.district ?? ""}`}>
                              <TableCell className="pl-9 text-xs text-muted-foreground">
                                {districtLabel}
                              </TableCell>
                              {counts(d, `${regionLabel}, ${districtLabel}`, {
                                region: regionQuery,
                                district: d.district ?? NOT_SPECIFIED,
                              })}
                            </TableRow>
                          );
                        })
                      : []),
                  ];
                })}
              </TableBody>
            </Table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function KindsCard({ data, onOpen }: { data: MonitoringObjects; onOpen: OpenList }) {
  const { t } = useTranslation();
  const open = (kind: OrganizationKind, key: ObjectItemKey, column: string) =>
    onOpen({
      title: `${t(`objectsOrganizationsList.kinds.${kind}`)} — ${column}`,
      key,
      kind,
    });
  const columns: { key: ObjectItemKey; field: "organizations" | "students" | "empty" | "full" }[] =
    [
      { key: "all", field: "organizations" },
      { key: "with_students", field: "students" },
      { key: "empty", field: "empty" },
      { key: "full", field: "full" },
    ];
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-bold">
          {t("monitoringCenter.objects.kinds.title")}
        </CardTitle>
        <CardDescription className="text-xs">
          {t("monitoringCenter.objects.kinds.description")}
        </CardDescription>
      </CardHeader>
      <CardContent>
        {data.kinds.length === 0 ? (
          <p className="py-4 text-center text-xs text-muted-foreground">
            {t("monitoringCenter.items.empty")}
          </p>
        ) : (
          <div className="overflow-x-auto rounded-md border border-border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("monitoringCenter.objects.kinds.kind")}</TableHead>
                  {columns.map((c) => (
                    <TableHead key={c.field} className="text-right">
                      {t(`monitoringCenter.objects.kinds.${c.field}`)}
                    </TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.kinds.map((k) => (
                  <TableRow key={k.kind}>
                    <TableCell className="text-xs font-medium text-foreground">
                      {t(`objectsOrganizationsList.kinds.${k.kind}`)}
                    </TableCell>
                    {columns.map((c) => (
                      <TableCell
                        key={c.field}
                        className={cn(
                          "text-right text-xs",
                          c.field === "full" && k.full > 0 && "text-destructive",
                        )}
                      >
                        <CountButton
                          value={k[c.field]}
                          label={t("monitoringCenter.openList")}
                          onClick={() =>
                            open(k.kind, c.key, t(`monitoringCenter.objects.kinds.${c.field}`))
                          }
                        />
                      </TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function ContractsCard({ data, canContracts }: { data: MonitoringObjects; canContracts: boolean }) {
  const { t } = useTranslation();
  const locale = dateLocale();
  const days = data.thresholds.contract_ending_days;
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-bold">
          {t("monitoringCenter.objects.contracts.title", { days })}
        </CardTitle>
        <CardDescription className="text-xs">
          {t("monitoringCenter.objects.contracts.description")}
        </CardDescription>
      </CardHeader>
      <CardContent>
        {data.contracts_ending.length === 0 ? (
          <p className="py-4 text-center text-xs text-muted-foreground">
            {t("monitoringCenter.objects.contracts.empty", { days })}
          </p>
        ) : (
          <ul className="divide-y divide-border">
            {data.contracts_ending.map((c) => (
              <li
                key={c.contract_id}
                className="flex flex-wrap items-center justify-between gap-2 py-2 text-xs first:pt-0 last:pb-0"
              >
                <div className="min-w-0">
                  {canContracts ? (
                    <Link
                      to={contractsHref(c.number)}
                      className="font-mono font-semibold text-foreground hover:text-primary hover:underline"
                    >
                      {c.number}
                    </Link>
                  ) : (
                    <span className="font-mono font-semibold text-foreground">{c.number}</span>
                  )}
                  <div className="text-muted-foreground">
                    {c.organization_name} ·{" "}
                    {t("monitoringCenter.objects.contracts.students", { count: c.students })}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <span className="tabular-nums text-muted-foreground">
                    {formatTashkentDate(c.end_date, locale)}
                  </span>
                  <Badge
                    variant="outline"
                    className={cn(
                      "text-[10px] font-semibold tabular-nums",
                      c.days_left <= 7
                        ? "border-destructive/30 bg-destructive/10 text-destructive"
                        : "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-400",
                    )}
                  >
                    {c.days_left === 0
                      ? t("monitoringCenter.objects.contracts.today")
                      : t("monitoringCenter.objects.contracts.daysLeft", { count: c.days_left })}
                  </Badge>
                  <Badge variant="secondary" className="text-[10px]">
                    {t(`monitoringCenter.objects.contracts.status.${c.status}`)}
                  </Badge>
                </div>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
