import type { TFunction } from "i18next";
import { AlertTriangle, ArrowDown, ArrowUp, ArrowUpDown, Loader2, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import { percentTone } from "@/components/admin/monitoring/percent-tone";
import { matchesSearch } from "@/components/admin/assignments/search-select-utils";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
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
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useAcademicYears, useAllFaculties } from "@/lib/api/academic";
import {
  useAttendanceDashboard,
  type AttendanceDashboardBucket,
  type AttendanceDashboardFilters,
  type AttendanceDashboardScope,
} from "@/lib/api/attendance";
import { usePracticeTypes } from "@/lib/api/practice-types";
import type { Semester, UUID } from "@/lib/api/types";
import { cn } from "@/lib/utils";
import { useAuthStore } from "@/stores/auth";

const ALL = "__all__";
const TOP_N = 10;

type Dimension = "faculties" | "directions" | "groups" | "courses";
type SortKey = "name" | "percent" | "students" | "below";

/**
 * Monitoring → Davomat dashboardi (2026-11-26).
 * Foiz — bugungacha davomat (jadvaldagi bilan bir xil); kesim foizi — talaba-amaliyot foizlarining
 * oddiy o'rtachasi. Reytinglar "meter list" ko'rinishida: bitta rang, 0–100% shkala, chegara chizig'i;
 * chegaradan pastlar rang bilan birga yozuvli belgi bilan ham ajratiladi (faqat rangga tayanmaydi).
 */
export function AttendanceDashboardPanel() {
  const { t } = useTranslation();
  const user = useAuthStore((s) => s.user);
  const facultyLocked = user?.role === "admin" && !!user.faculty_id;

  const academicYears = useAcademicYears();
  const faculties = useAllFaculties();
  const practiceTypes = usePracticeTypes(true);

  const [filters, setFilters] = useState<AttendanceDashboardFilters>({ scope: "active" });
  const [yearTouched, setYearTouched] = useState(false);
  // Standart: faol o'quv yili (foydalanuvchi o'zgartirmaguncha)
  const activeYearId = academicYears.data?.find((y) => y.is_active)?.id;
  useEffect(() => {
    if (!yearTouched && activeYearId) {
      setFilters((f) => (f.academic_year_id ? f : { ...f, academic_year_id: activeYearId }));
    }
  }, [activeYearId, yearTouched]);

  const ready = !!academicYears.data || academicYears.isError;
  const { data, isPending, isFetching, error } = useAttendanceDashboard(filters, {
    enabled: ready,
  });

  const set = (patch: Partial<AttendanceDashboardFilters>) =>
    setFilters((f) => ({ ...f, ...patch }));
  const pick = (v: string) => (v === ALL ? undefined : v);
  const threshold = data?.threshold ?? 60;

  const ranked = (list: AttendanceDashboardBucket[] | undefined, dir: "asc" | "desc") =>
    [...(list ?? [])]
      .filter((b) => b.percent !== null && b.id !== null)
      .sort((a, b) =>
        dir === "asc"
          ? (a.percent ?? 0) - (b.percent ?? 0) || b.students - a.students
          : (b.percent ?? 0) - (a.percent ?? 0) || b.students - a.students,
      )
      .slice(0, TOP_N);

  const o = data?.overall;

  return (
    <div className="space-y-4">
      {/* Filtrlar — bitta qatorda, grafiklar ustida */}
      <div className="flex flex-wrap items-center gap-2">
        <Select
          value={filters.scope ?? "active"}
          onValueChange={(v) => set({ scope: v as AttendanceDashboardScope })}
        >
          <SelectTrigger
            className="w-full sm:w-[220px]"
            aria-label={t("attendanceDashboard.scope")}
          >
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="active">{t("attendanceDashboard.scopeActive")}</SelectItem>
            <SelectItem value="completed">{t("attendanceDashboard.scopeCompleted")}</SelectItem>
            <SelectItem value="active_completed">{t("attendanceDashboard.scopeBoth")}</SelectItem>
          </SelectContent>
        </Select>
        <Select
          value={filters.academic_year_id ?? ALL}
          onValueChange={(v) => {
            setYearTouched(true);
            set({ academic_year_id: pick(v) as UUID | undefined });
          }}
        >
          <SelectTrigger className="w-full sm:w-[170px]" aria-label={t("common.academicYear")}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent className="max-h-[300px]">
            <SelectItem value={ALL}>{t("pendingReviews.filters.allYears")}</SelectItem>
            {(academicYears.data ?? []).map((y) => (
              <SelectItem key={y.id} value={y.id}>
                {y.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select
          value={filters.semester ?? ALL}
          onValueChange={(v) => set({ semester: pick(v) as Semester | undefined })}
        >
          <SelectTrigger className="w-full sm:w-[170px]" aria-label={t("common.semester")}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>{t("pendingReviews.filters.allSemesters")}</SelectItem>
            <SelectItem value="fall">{t("common.semesterFall")}</SelectItem>
            <SelectItem value="spring">{t("common.semesterSpring")}</SelectItem>
          </SelectContent>
        </Select>
        <Select
          value={filters.practice_type_id ?? ALL}
          onValueChange={(v) => set({ practice_type_id: pick(v) as UUID | undefined })}
        >
          <SelectTrigger className="w-full sm:w-[220px]" aria-label={t("common.practiceType")}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent className="max-h-[300px]">
            <SelectItem value={ALL}>{t("pendingReviews.filters.allTypes")}</SelectItem>
            {(practiceTypes.data ?? []).map((p) => (
              <SelectItem key={p.id} value={p.id}>
                {p.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {!facultyLocked && (
          <Select
            value={filters.faculty_id ?? ALL}
            onValueChange={(v) => set({ faculty_id: pick(v) as UUID | undefined })}
          >
            <SelectTrigger className="w-full sm:w-[220px]" aria-label={t("common.faculty")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent className="max-h-[300px]">
              <SelectItem value={ALL}>{t("pendingReviews.allFaculties")}</SelectItem>
              {(faculties.data ?? []).map((f) => (
                <SelectItem key={f.id} value={f.id}>
                  {f.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
        {isFetching && <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />}
      </div>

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

      {data && o && (
        <>
          {/* KPI qatori */}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <StatTile label={t("attendanceDashboard.kpi.assignments")} value={o.assignments} />
            <StatTile label={t("attendanceDashboard.kpi.students")} value={o.students} />
            <StatTile
              label={t("attendanceDashboard.kpi.average")}
              value={o.percent !== null ? `${o.percent}%` : "—"}
              valueClass={percentTone(o.percent)}
              hint={
                o.not_started > 0
                  ? t("attendanceDashboard.kpi.notStarted", { n: o.not_started })
                  : undefined
              }
            />
            <StatTile
              label={t("attendanceDashboard.kpi.below", { n: threshold })}
              value={o.below_threshold}
              valueClass={o.below_threshold > 0 ? "text-destructive" : undefined}
              icon={o.below_threshold > 0}
            />
          </div>

          {o.assignments === 0 ? (
            <p className="rounded-lg border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
              {t("attendanceDashboard.empty")}
            </p>
          ) : (
            <>
              <div className="grid gap-4 lg:grid-cols-2">
                <RankingCard
                  title={t("attendanceDashboard.lowestFaculties", { n: TOP_N })}
                  items={ranked(data.faculties, "asc")}
                  threshold={threshold}
                />
                <RankingCard
                  title={t("attendanceDashboard.highestFaculties", { n: TOP_N })}
                  items={ranked(data.faculties, "desc")}
                  threshold={threshold}
                />
                <RankingCard
                  title={t("attendanceDashboard.bestDirections", { n: TOP_N })}
                  items={ranked(data.directions, "desc")}
                  threshold={threshold}
                  showFaculty
                />
                <RankingCard
                  title={t("attendanceDashboard.worstDirections", { n: TOP_N })}
                  items={ranked(data.directions, "asc")}
                  threshold={threshold}
                  showFaculty
                />
              </div>
              <BreakdownTable data={data} threshold={threshold} />
            </>
          )}
        </>
      )}
    </div>
  );
}

function StatTile({
  label,
  value,
  valueClass,
  hint,
  icon = false,
}: {
  label: string;
  value: number | string;
  valueClass?: string;
  hint?: string;
  icon?: boolean;
}) {
  return (
    <div className="rounded-lg border border-border p-4">
      <div className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
        {icon && <AlertTriangle className="h-3.5 w-3.5 text-destructive" aria-hidden />}
        {label}
      </div>
      <div className={cn("mt-1 text-3xl font-black text-foreground", valueClass)}>{value}</div>
      {hint && <div className="mt-0.5 text-xs text-muted-foreground">{hint}</div>}
    </div>
  );
}

function bucketName(b: AttendanceDashboardBucket, t: TFunction): string {
  if (b.course !== undefined && b.course !== null && !b.name)
    return t("common.courseN", { n: b.course });
  if (!b.name) return t("attendanceDashboard.unknown");
  return b.code ? `${b.code} · ${b.name}` : b.name;
}

/** "Meter list": nom, 0–100% shkaladagi ingichka ustun (bitta rang) va foiz; chegara chizig'i. */
function RankingCard({
  title,
  items,
  threshold,
  showFaculty = false,
}: {
  title: string;
  items: AttendanceDashboardBucket[];
  threshold: number;
  showFaculty?: boolean;
}) {
  const { t } = useTranslation();
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-bold">{title}</CardTitle>
        <CardDescription className="text-xs">
          {t("attendanceDashboard.rankingHint", { n: threshold })}
        </CardDescription>
      </CardHeader>
      <CardContent>
        {items.length === 0 ? (
          <p className="text-xs text-muted-foreground">{t("attendanceDashboard.noData")}</p>
        ) : (
          <ol className="space-y-2.5">
            {items.map((b, i) => {
              const p = b.percent ?? 0;
              const below = p < threshold;
              const name = bucketName(b, t);
              const details = t("attendanceDashboard.rowDetails", {
                name,
                percent: p,
                students: b.students,
                below: b.below_threshold,
              });
              return (
                <li key={b.id ?? i} title={details} aria-label={details} className="group">
                  <div className="flex items-baseline justify-between gap-2 text-xs">
                    <span className="min-w-0 truncate">
                      <span className="mr-1.5 tabular-nums text-muted-foreground">{i + 1}.</span>
                      <span className="font-medium text-foreground">{name}</span>
                      {showFaculty && b.faculty_name && (
                        <span className="text-muted-foreground"> · {b.faculty_name}</span>
                      )}
                    </span>
                    <span className="flex shrink-0 items-center gap-1.5">
                      {below && (
                        <span className="rounded bg-destructive/10 px-1 py-px text-[10px] font-semibold text-destructive">
                          {t("attendanceDashboard.belowBadge", { n: threshold })}
                        </span>
                      )}
                      <span className="w-10 text-right font-bold tabular-nums text-foreground">
                        {p}%
                      </span>
                    </span>
                  </div>
                  <div className="relative mt-1 h-2 rounded-sm bg-muted">
                    <div
                      className="h-2 rounded-r-[4px] bg-primary transition-opacity group-hover:opacity-80"
                      style={{ width: `${Math.max(0, Math.min(100, p))}%` }}
                    />
                    {/* Chegara chizig'i */}
                    <div
                      className="absolute -top-0.5 h-3 border-l border-dashed border-foreground/40"
                      style={{ left: `${threshold}%` }}
                      aria-hidden
                    />
                  </div>
                </li>
              );
            })}
          </ol>
        )}
      </CardContent>
    </Card>
  );
}

function BreakdownTable({
  data,
  threshold,
}: {
  data: {
    faculties: AttendanceDashboardBucket[];
    directions: AttendanceDashboardBucket[];
    groups: AttendanceDashboardBucket[];
    courses: AttendanceDashboardBucket[];
  };
  threshold: number;
}) {
  const { t } = useTranslation();
  const [dim, setDim] = useState<Dimension>("faculties");
  const [sort, setSort] = useState<{ key: SortKey; dir: "asc" | "desc" }>({
    key: "percent",
    dir: "asc",
  });
  const [q, setQ] = useState("");

  const rows = useMemo(() => {
    const list = data[dim].filter((b) =>
      matchesSearch(
        [bucketName(b, t), b.faculty_name, b.direction_name].filter(Boolean).join(" "),
        q,
      ),
    );
    const val = (b: AttendanceDashboardBucket): number | string => {
      if (sort.key === "name") return dim === "courses" ? (b.course ?? 99) : bucketName(b, t);
      if (sort.key === "students") return b.students;
      if (sort.key === "below") return b.below_threshold;
      return b.percent ?? (sort.dir === "asc" ? 999 : -1); // o'lchanmaganlar oxirida
    };
    return [...list].sort((a, b) => {
      const x = val(a);
      const y = val(b);
      const c = typeof x === "string" ? x.localeCompare(String(y)) : x - (y as number);
      return sort.dir === "asc" ? c : -c;
    });
  }, [data, dim, sort, q, t]);

  const toggle = (key: SortKey) =>
    setSort((s) =>
      s.key === key ? { key, dir: s.dir === "asc" ? "desc" : "asc" } : { key, dir: "asc" },
    );
  const sortIcon = (k: SortKey) =>
    sort.key !== k ? (
      <ArrowUpDown className="h-3 w-3 opacity-40" />
    ) : sort.dir === "asc" ? (
      <ArrowUp className="h-3 w-3" />
    ) : (
      <ArrowDown className="h-3 w-3" />
    );
  const head = (k: SortKey, label: string, className?: string) => (
    <TableHead className={className}>
      <button
        type="button"
        onClick={() => toggle(k)}
        className="inline-flex items-center gap-1 hover:text-foreground"
      >
        {label}
        {sortIcon(k)}
      </button>
    </TableHead>
  );

  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-bold">{t("attendanceDashboard.breakdown")}</CardTitle>
        <CardDescription className="text-xs">
          {t("attendanceDashboard.breakdownHint")}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <Tabs value={dim} onValueChange={(v) => setDim(v as Dimension)}>
            <TabsList className="h-auto flex-wrap">
              {(["faculties", "directions", "groups", "courses"] as const).map((d) => (
                <TabsTrigger key={d} value={d}>
                  {t(`attendanceDashboard.dims.${d}`)} ({data[d].length})
                </TabsTrigger>
              ))}
            </TabsList>
          </Tabs>
          {dim !== "courses" && (
            <div className="relative w-full sm:w-60">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                type="search"
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder={t("attendanceDashboard.searchPlaceholder")}
                aria-label={t("attendanceDashboard.searchPlaceholder")}
                className="pl-9"
              />
            </div>
          )}
        </div>
        <div className="max-h-[480px] overflow-auto rounded-lg border border-border">
          <Table>
            <TableHeader>
              <TableRow>
                {head("name", t(`attendanceDashboard.dimName.${dim}`))}
                {head("students", t("attendanceDashboard.cols.students"), "text-right")}
                {head("percent", t("attendanceDashboard.cols.percent"), "w-[200px]")}
                {head("below", t("attendanceDashboard.cols.below", { n: threshold }), "text-right")}
                <TableHead className="hidden text-right md:table-cell">
                  {t("attendanceDashboard.cols.days")}
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((b, i) => (
                <TableRow key={`${b.id ?? "none"}-${b.course ?? i}`}>
                  <TableCell className="text-sm">
                    <div className="font-medium">{bucketName(b, t)}</div>
                    {(b.direction_name || b.faculty_name) && dim !== "faculties" && (
                      <div className="max-w-[320px] truncate text-xs text-muted-foreground">
                        {[dim === "groups" ? b.direction_name : null, b.faculty_name]
                          .filter(Boolean)
                          .join(" · ")}
                      </div>
                    )}
                  </TableCell>
                  <TableCell className="text-right text-sm tabular-nums">
                    {b.students}
                    {b.not_started > 0 && (
                      <div className="text-[11px] text-muted-foreground">
                        {t("attendanceDashboard.notStartedShort", { n: b.not_started })}
                      </div>
                    )}
                  </TableCell>
                  <TableCell>
                    <div className="flex items-center gap-2">
                      <div className="relative h-2 flex-1 rounded-sm bg-muted">
                        <div
                          className="h-2 rounded-r-[4px] bg-primary"
                          style={{ width: `${b.percent ?? 0}%` }}
                        />
                      </div>
                      <span className="w-10 text-right text-sm font-bold tabular-nums">
                        {b.percent !== null ? `${b.percent}%` : "—"}
                      </span>
                    </div>
                  </TableCell>
                  <TableCell
                    className={cn(
                      "text-right text-sm tabular-nums",
                      b.below_threshold > 0 && "font-semibold text-destructive",
                    )}
                  >
                    {b.below_threshold}
                  </TableCell>
                  <TableCell className="hidden text-right text-xs tabular-nums text-muted-foreground md:table-cell">
                    {b.green_days} / {b.expected_days}
                  </TableCell>
                </TableRow>
              ))}
              {rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={5} className="py-6 text-center text-sm text-muted-foreground">
                    {t("attendanceDashboard.noData")}
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </div>
      </CardContent>
    </Card>
  );
}
