import { FileSpreadsheet, Loader2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { toast } from "sonner";

import {
  MonitoringFiltersBar,
  MonitoringScopeNote,
} from "@/components/admin/monitoring/monitoring-filters-bar";
import {
  useAdminPermission,
  type MonitoringFiltersState,
} from "@/components/admin/monitoring/use-monitoring-filters";
import {
  TaskItemsDialog,
  type TaskItemsTarget,
} from "@/components/admin/monitoring/task-items-dialog";
import { formatTashkentDate } from "@/components/attendance/attendance-date-utils";
import { Alert, AlertDescription } from "@/components/ui/alert";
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
  useMonitoringTasks,
  type FunnelKey,
  type MonitoringTasks,
  type TaskCardKey,
  type TaskItemKey,
} from "@/lib/api/monitoring";
import {
  pendingReviewsHref,
  queueAgeRange,
  type MonitoringFilters,
  type PendingKindLink,
} from "@/lib/monitoring-filters";
import { cn } from "@/lib/utils";

const CARD_KEYS: TaskCardKey[] = [
  "given",
  "not_started",
  "submitted",
  "approved",
  "rejected",
  "overdue",
];

const CARD_TONE: Record<TaskCardKey, (count: number) => string> = {
  given: () => "text-foreground",
  not_started: () => "text-foreground",
  submitted: () => "text-info",
  approved: () => "text-success",
  rejected: (n) => (n > 0 ? "text-amber-600 dark:text-amber-400" : "text-foreground"),
  overdue: (n) => (n > 0 ? "text-destructive" : "text-foreground"),
};

/** Voronka bosqichi → ro'yxat kaliti */
const FUNNEL_ITEMS: Record<FunnelKey, TaskItemKey> = {
  given: "given",
  submitted: "submitted_any",
  reviewed: "reviewed",
  accepted: "approved",
};

type PendingLink = (
  kind: PendingKindLink,
  extra?: { from?: string; to?: string; filters?: MonitoringFilters },
) => string | undefined;

/**
 * Monitoring → Topshiriqlar ijrosi (TZ «Monitoring kengaytirish» 3.1, 2026-12-20).
 * Faqat o'qish; har son bosiladi — ro'yxat oynasi yoki «Baholanmagan ishlar» sahifasi ochiladi.
 */
export function TasksExecutionPanel({
  state,
  enabled,
}: {
  state: MonitoringFiltersState;
  enabled: boolean;
}) {
  const { t } = useTranslation();
  const { filters, activeYearId, facultyLocked } = state;
  const canPractice = useAdminPermission("practice");
  const { data, isPending, isFetching, error } = useMonitoringTasks(filters, enabled);
  const [target, setTarget] = useState<TaskItemsTarget | null>(null);
  const [downloading, setDownloading] = useState(false);

  const pendingLink: PendingLink = (kind, extra = {}) =>
    canPractice
      ? pendingReviewsHref(extra.filters ?? filters, {
          kind,
          activeYearId,
          facultyLocked,
          from: extra.from,
          to: extra.to,
        })
      : undefined;

  const handleExcel = async () => {
    setDownloading(true);
    try {
      await downloadMonitoringExcel("tasks", filters);
      toast.success(t("excelReports.downloaded", { name: t("monitoringCenter.tasks.title") }));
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
                    {t("monitoringCenter.tasks.title")}
                  </CardTitle>
                  <CardDescription className="text-xs">
                    {t("monitoringCenter.tasks.description")}
                  </CardDescription>
                </div>
                <div className="flex flex-wrap gap-2">
                  {canPractice && (
                    <Button asChild variant="outline" size="sm" className="text-xs">
                      <Link to="/admin/task-templates">{t("adminMonitoring.tasks.templates")}</Link>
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
              <div className="grid gap-3 sm:grid-cols-3 xl:grid-cols-6">
                {CARD_KEYS.map((key) => {
                  const card = data.cards[key];
                  const label = t(`monitoringCenter.tasks.cards.${key}`);
                  return (
                    <button
                      key={key}
                      type="button"
                      onClick={() => setTarget({ title: label, status: key })}
                      title={t("monitoringCenter.openList")}
                      className="rounded-lg border border-border p-3 text-left transition-colors hover:border-primary/50 hover:bg-muted/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <div className="text-xs font-medium text-muted-foreground">{label}</div>
                      <div
                        className={cn(
                          "mt-1 text-2xl font-black tabular-nums",
                          CARD_TONE[key](card.count),
                        )}
                      >
                        {card.count}
                      </div>
                      <div className="text-[11px] tabular-nums text-muted-foreground">
                        {card.percent !== null ? `${card.percent}%` : "—"}
                      </div>
                    </button>
                  );
                })}
              </div>
              <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs">
                <CountLink
                  href={pendingLink("journals")}
                  text={t("monitoringCenter.tasks.otherPending.journals", {
                    n: data.other_pending.journals,
                  })}
                />
                <CountLink
                  href={pendingLink("analyses")}
                  text={t("monitoringCenter.tasks.otherPending.analyses", {
                    n: data.other_pending.analyses,
                  })}
                />
              </div>
              <MonitoringScopeNote summary={data.filters_summary} />
            </CardContent>
          </Card>

          <div className="grid gap-4 lg:grid-cols-2">
            <FunnelCard data={data} onOpen={setTarget} />
            <QueueAgeCard data={data} pendingLink={pendingLink} />
          </div>

          <WeeklyCard weekly={data.weekly} />

          <TemplatesCard data={data} onOpen={setTarget} />

          <FacultiesCard
            data={data}
            filters={filters}
            facultyLocked={facultyLocked}
            onFaculty={(id) => state.setFilters({ faculty: id })}
            onOpen={setTarget}
            pendingLink={pendingLink}
          />
        </>
      )}

      <TaskItemsDialog
        target={target}
        filters={filters}
        pendingHref={pendingLink(
          "tasks",
          target?.faculty ? { filters: { ...filters, faculty: target.faculty } } : {},
        )}
        onClose={() => setTarget(null)}
      />
    </div>
  );
}

/** Son — ruxsat bo'lsa havola, bo'lmasa oddiy matn. */
function CountLink({ href, text, className }: { href?: string; text: string; className?: string }) {
  if (!href) return <span className={cn("text-muted-foreground", className)}>{text}</span>;
  return (
    <Link
      to={href}
      className={cn(
        "text-muted-foreground underline-offset-2 hover:text-primary hover:underline",
        className,
      )}
    >
      {text}
    </Link>
  );
}

function FunnelCard({
  data,
  onOpen,
}: {
  data: MonitoringTasks;
  onOpen: (target: TaskItemsTarget) => void;
}) {
  const { t } = useTranslation();
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-bold">
          {t("monitoringCenter.tasks.funnel.title")}
        </CardTitle>
        <CardDescription className="text-xs">
          {t("monitoringCenter.tasks.funnel.description")}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ol className="space-y-3">
          {data.funnel.map((stage) => {
            const label = t(`monitoringCenter.tasks.funnel.${stage.key}`);
            const width = Math.max(0, Math.min(100, stage.percent ?? 0));
            return (
              <li key={stage.key}>
                <button
                  type="button"
                  className="group w-full rounded-sm text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  onClick={() => onOpen({ title: label, status: FUNNEL_ITEMS[stage.key] })}
                  title={t("monitoringCenter.openList")}
                >
                  <div className="flex items-baseline justify-between gap-2 text-xs">
                    <span className="font-medium text-foreground">{label}</span>
                    <span className="flex items-baseline gap-2 tabular-nums">
                      {stage.loss !== null && stage.loss > 0 && (
                        <span
                          className="rounded bg-destructive/10 px-1 py-px text-[10px] font-semibold text-destructive"
                          title={t("monitoringCenter.tasks.funnel.lossTitle")}
                        >
                          {t("monitoringCenter.tasks.funnel.loss", { n: stage.loss })}
                        </span>
                      )}
                      <span className="font-bold text-foreground">{stage.count}</span>
                      <span className="w-12 text-right text-muted-foreground">
                        {stage.percent !== null ? `${stage.percent}%` : "—"}
                      </span>
                    </span>
                  </div>
                  <div className="mt-1 h-2.5 rounded-sm bg-muted">
                    <div
                      className="h-2.5 rounded-sm bg-primary transition-opacity group-hover:opacity-80"
                      style={{ width: `${width}%` }}
                    />
                  </div>
                </button>
              </li>
            );
          })}
        </ol>
      </CardContent>
    </Card>
  );
}

function QueueAgeCard({ data, pendingLink }: { data: MonitoringTasks; pendingLink: PendingLink }) {
  const { t } = useTranslation();
  const max = Math.max(1, ...data.queue_age.map((b) => b.total));
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-bold">
          {t("monitoringCenter.tasks.queue.title")}
        </CardTitle>
        <CardDescription className="text-xs">
          {t("monitoringCenter.tasks.queue.description")}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="space-y-3">
          {data.queue_age.map((b) => {
            const range = queueAgeRange(data.today, b.min_days, b.max_days);
            const danger = b.max_days === null;
            const label =
              b.max_days === null
                ? t("monitoringCenter.tasks.queue.rangeOpen", { min: b.min_days })
                : t("monitoringCenter.tasks.queue.range", { min: b.min_days, max: b.max_days });
            const href = pendingLink("tasks", range);
            const bar = (
              <div className="mt-1 h-2.5 rounded-sm bg-muted">
                <div
                  className={cn(
                    "h-2.5 rounded-sm transition-opacity group-hover:opacity-80",
                    danger ? "bg-destructive" : "bg-primary",
                  )}
                  style={{ width: `${(b.total / max) * 100}%` }}
                />
              </div>
            );
            return (
              <li key={b.key}>
                <div className="flex items-baseline justify-between gap-2 text-xs">
                  <span
                    className={cn(
                      "font-medium",
                      danger && b.total > 0 ? "text-destructive" : "text-foreground",
                    )}
                  >
                    {label}
                  </span>
                  <span
                    className={cn(
                      "font-bold tabular-nums",
                      danger && b.total > 0 ? "text-destructive" : "text-foreground",
                    )}
                  >
                    {b.total}
                  </span>
                </div>
                {href ? (
                  <Link to={href} className="group block" title={t("monitoringCenter.openList")}>
                    {bar}
                  </Link>
                ) : (
                  bar
                )}
                <div className="mt-0.5 flex flex-wrap gap-x-3 text-[11px]">
                  <CountLink
                    href={pendingLink("tasks", range)}
                    text={t("monitoringCenter.tasks.queue.tasks", { n: b.tasks })}
                  />
                  <CountLink
                    href={pendingLink("journals", range)}
                    text={t("monitoringCenter.tasks.queue.journals", { n: b.journals })}
                  />
                  <CountLink
                    href={pendingLink("analyses", range)}
                    text={t("monitoringCenter.tasks.queue.analyses", { n: b.analyses })}
                  />
                </div>
              </li>
            );
          })}
        </ul>
      </CardContent>
    </Card>
  );
}

/** Eng yaqin "chiroyli" yuqori chegara (1, 2, 5 × 10ⁿ). */
function niceCeil(v: number): number {
  if (v <= 5) return 5;
  const pow = 10 ** Math.floor(Math.log10(v));
  for (const m of [1, 2, 5, 10]) if (m * pow >= v) return m * pow;
  return 10 * pow;
}

function WeeklyCard({ weekly }: { weekly: MonitoringTasks["weekly"] }) {
  const { t } = useTranslation();
  const locale = dateLocale();
  const W = 720;
  const H = 220;
  const PL = 36;
  const PR = 14;
  const PT = 14;
  const PB = 30;
  const top = niceCeil(Math.max(0, ...weekly.flatMap((w) => [w.submitted, w.reviewed])));
  const x = (i: number) => PL + (i * (W - PL - PR)) / Math.max(1, weekly.length - 1);
  const y = (v: number) => PT + (H - PT - PB) * (1 - v / top);
  const line = (key: "submitted" | "reviewed") =>
    weekly.map((w, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(w[key]).toFixed(1)}`).join(" ");
  const fmt = (d: string) => formatTashkentDate(d, locale, { day: "2-digit", month: "2-digit" });
  const lastParity = (weekly.length - 1) % 2;

  return (
    <Card>
      <CardHeader className="pb-2">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <CardTitle className="text-sm font-bold">
              {t("monitoringCenter.tasks.weekly.title")}
            </CardTitle>
            <CardDescription className="text-xs">
              {t("monitoringCenter.tasks.weekly.description")}
            </CardDescription>
          </div>
          <div className="flex items-center gap-4 text-xs text-muted-foreground" aria-hidden>
            <span className="flex items-center gap-1.5">
              <svg width="18" height="6">
                <line x1="0" y1="3" x2="18" y2="3" className="stroke-primary" strokeWidth="2" />
              </svg>
              {t("monitoringCenter.tasks.weekly.submitted")}
            </span>
            <span className="flex items-center gap-1.5">
              <svg width="18" height="6">
                <line
                  x1="0"
                  y1="3"
                  x2="18"
                  y2="3"
                  className="stroke-success"
                  strokeWidth="2"
                  strokeDasharray="5 3"
                />
              </svg>
              {t("monitoringCenter.tasks.weekly.reviewed")}
            </span>
          </div>
        </div>
      </CardHeader>
      <CardContent>
        <svg
          viewBox={`0 0 ${W} ${H}`}
          className="h-auto w-full"
          role="img"
          aria-label={t("monitoringCenter.tasks.weekly.aria")}
        >
          {[0, 0.5, 1].map((f) => (
            <g key={f}>
              <line
                x1={PL}
                x2={W - PR}
                y1={y(top * f)}
                y2={y(top * f)}
                className="stroke-border"
                strokeDasharray={f ? "3 3" : undefined}
              />
              <text
                x={PL - 6}
                y={y(top * f)}
                textAnchor="end"
                dominantBaseline="middle"
                className="fill-muted-foreground text-[10px]"
              >
                {Math.round(top * f)}
              </text>
            </g>
          ))}
          <path d={line("submitted")} fill="none" className="stroke-primary" strokeWidth={2} />
          <path
            d={line("reviewed")}
            fill="none"
            className="stroke-success"
            strokeWidth={2}
            strokeDasharray="6 4"
          />
          {weekly.map((w, i) => {
            const tip = t("monitoringCenter.tasks.weekly.point", {
              week: fmt(w.week_start),
              submitted: w.submitted,
              reviewed: w.reviewed,
            });
            return (
              <g key={w.week_start}>
                <title>{tip}</title>
                <rect
                  x={x(i) - 14}
                  y={PT}
                  width={28}
                  height={H - PT - PB}
                  className="fill-transparent hover:fill-muted/60"
                />
                <circle cx={x(i)} cy={y(w.submitted)} r={3} className="fill-primary" />
                <circle cx={x(i)} cy={y(w.reviewed)} r={3} className="fill-success" />
                {i % 2 === lastParity && (
                  <text
                    x={x(i)}
                    y={H - 10}
                    textAnchor="middle"
                    className="fill-muted-foreground text-[10px]"
                  >
                    {fmt(w.week_start)}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
        {/* Ekran o'quvchilar uchun jadval */}
        <table className="sr-only">
          <caption>{t("monitoringCenter.tasks.weekly.title")}</caption>
          <thead>
            <tr>
              <th>{t("monitoringCenter.tasks.weekly.weekOf")}</th>
              <th>{t("monitoringCenter.tasks.weekly.submitted")}</th>
              <th>{t("monitoringCenter.tasks.weekly.reviewed")}</th>
            </tr>
          </thead>
          <tbody>
            {weekly.map((w) => (
              <tr key={w.week_start}>
                <td>{fmt(w.week_start)}</td>
                <td>{w.submitted}</td>
                <td>{w.reviewed}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </CardContent>
    </Card>
  );
}

function TemplatesCard({
  data,
  onOpen,
}: {
  data: MonitoringTasks;
  onOpen: (target: TaskItemsTarget) => void;
}) {
  const { t } = useTranslation();
  const rows = data.templates.lowest;
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-bold">
          {t("monitoringCenter.tasks.templates.title")}
        </CardTitle>
        <CardDescription className="text-xs">
          {t("monitoringCenter.tasks.templates.description", { n: data.templates.min_tasks })}
        </CardDescription>
      </CardHeader>
      <CardContent>
        {rows.length === 0 ? (
          <p className="text-xs text-muted-foreground">
            {t("monitoringCenter.tasks.templates.empty")}
          </p>
        ) : (
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("monitoringCenter.tasks.templates.task")}</TableHead>
                  <TableHead className="text-right">
                    {t("monitoringCenter.tasks.templates.given")}
                  </TableHead>
                  <TableHead className="w-[30%]">
                    {t("monitoringCenter.tasks.templates.submitted")}
                  </TableHead>
                  <TableHead className="text-right">
                    {t("monitoringCenter.tasks.templates.rejected")}
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((r) => {
                  const p = r.submitted_percent ?? 0;
                  return (
                    <TableRow
                      key={r.template_id}
                      className="cursor-pointer"
                      onClick={() =>
                        onOpen({ title: r.title, status: "given", templateId: r.template_id })
                      }
                    >
                      <TableCell className="text-xs">
                        <button
                          type="button"
                          className="text-left font-medium text-foreground hover:text-primary hover:underline"
                          onClick={(e) => {
                            e.stopPropagation();
                            onOpen({ title: r.title, status: "given", templateId: r.template_id });
                          }}
                        >
                          {r.title}
                        </button>
                        <div className="text-muted-foreground">
                          {[
                            r.course !== null
                              ? t("monitoringCenter.tasks.templates.course", { n: r.course })
                              : null,
                            r.semester
                              ? t(`common.semester${r.semester === "fall" ? "Fall" : "Spring"}`)
                              : null,
                          ]
                            .filter(Boolean)
                            .join(" · ")}
                        </div>
                      </TableCell>
                      <TableCell className="text-right text-xs tabular-nums">{r.given}</TableCell>
                      <TableCell className="text-xs">
                        <div className="flex items-center gap-2">
                          <div className="h-2 flex-1 rounded-sm bg-muted">
                            <div
                              className="h-2 rounded-sm bg-primary"
                              style={{ width: `${Math.max(0, Math.min(100, p))}%` }}
                            />
                          </div>
                          <span className="w-12 text-right font-semibold tabular-nums">
                            {r.submitted_percent !== null ? `${r.submitted_percent}%` : "—"}
                          </span>
                        </div>
                      </TableCell>
                      <TableCell
                        className={cn(
                          "text-right text-xs tabular-nums",
                          (r.rejected_percent ?? 0) >= 20 && "font-semibold text-destructive",
                        )}
                      >
                        {r.rejected_percent !== null ? `${r.rejected_percent}%` : "—"}
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function FacultiesCard({
  data,
  filters,
  facultyLocked,
  onFaculty,
  onOpen,
  pendingLink,
}: {
  data: MonitoringTasks;
  filters: MonitoringFilters;
  facultyLocked: boolean;
  onFaculty: (id: string) => void;
  onOpen: (target: TaskItemsTarget) => void;
  pendingLink: PendingLink;
}) {
  const { t } = useTranslation();
  const rows = data.faculties;
  const numberButton = (value: number, target: TaskItemsTarget, className?: string) => (
    <button
      type="button"
      className={cn("tabular-nums hover:text-primary hover:underline", className)}
      onClick={() => onOpen(target)}
      title={t("monitoringCenter.openList")}
    >
      {value}
    </button>
  );
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-bold">
          {t("monitoringCenter.tasks.faculties.title")}
        </CardTitle>
        <CardDescription className="text-xs">
          {facultyLocked
            ? t("monitoringCenter.tasks.faculties.descriptionLocked")
            : t("monitoringCenter.tasks.faculties.description")}
        </CardDescription>
      </CardHeader>
      <CardContent>
        {rows.length === 0 ? (
          <p className="text-xs text-muted-foreground">{t("monitoringCenter.tasks.empty")}</p>
        ) : (
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("monitoringCenter.tasks.faculties.faculty")}</TableHead>
                  <TableHead className="text-right">
                    {t("monitoringCenter.tasks.cards.given")}
                  </TableHead>
                  <TableHead className="text-right">
                    {t("monitoringCenter.tasks.faculties.submittedPercent")}
                  </TableHead>
                  <TableHead className="text-right">
                    {t("monitoringCenter.tasks.faculties.approvedPercent")}
                  </TableHead>
                  <TableHead className="text-right">
                    {t("monitoringCenter.tasks.cards.submitted")}
                  </TableHead>
                  <TableHead className="text-right">
                    {t("monitoringCenter.tasks.cards.overdue")}
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((r) => {
                  const id = r.faculty_id ?? undefined;
                  const scoped = id ? { ...filters, faculty: id } : filters;
                  const inReviewHref = id ? pendingLink("tasks", { filters: scoped }) : undefined;
                  return (
                    <TableRow key={r.faculty_id ?? "none"}>
                      <TableCell className="text-xs font-medium">
                        {id && !facultyLocked && filters.faculty !== id ? (
                          <button
                            type="button"
                            className="text-left hover:text-primary hover:underline"
                            onClick={() => onFaculty(id)}
                            title={t("monitoringCenter.tasks.faculties.filterBy")}
                          >
                            {r.faculty_name}
                          </button>
                        ) : (
                          r.faculty_name
                        )}
                      </TableCell>
                      <TableCell className="text-right text-xs">
                        {id
                          ? numberButton(r.given, {
                              title: `${r.faculty_name} — ${t("monitoringCenter.tasks.cards.given")}`,
                              status: "given",
                              faculty: id,
                            })
                          : r.given}
                      </TableCell>
                      <TableCell className="text-right text-xs tabular-nums">
                        {r.submitted_percent !== null ? `${r.submitted_percent}%` : "—"}
                      </TableCell>
                      <TableCell className="text-right text-xs tabular-nums">
                        {r.approved_percent !== null ? `${r.approved_percent}%` : "—"}
                      </TableCell>
                      <TableCell className="text-right text-xs tabular-nums">
                        {inReviewHref ? (
                          <Link to={inReviewHref} className="hover:text-primary hover:underline">
                            {r.in_review}
                          </Link>
                        ) : (
                          r.in_review
                        )}
                      </TableCell>
                      <TableCell className="text-right text-xs">
                        {id
                          ? numberButton(
                              r.overdue,
                              {
                                title: `${r.faculty_name} — ${t("monitoringCenter.tasks.cards.overdue")}`,
                                status: "overdue",
                                faculty: id,
                              },
                              r.overdue > 0 ? "font-semibold text-destructive" : undefined,
                            )
                          : r.overdue}
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
