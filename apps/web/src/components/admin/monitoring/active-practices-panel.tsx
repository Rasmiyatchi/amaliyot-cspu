import { Activity, AlertTriangle, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { GroupSearchSelect } from "@/components/admin/assignments/group-search-select";
import { percentTone } from "@/components/admin/monitoring/percent-tone";
import { StudentPracticeDialog } from "@/components/admin/monitoring/student-practice-dialog";
import { ListPagination } from "@/components/admin/students/list-pagination";
import { formatTashkentDate } from "@/components/attendance/attendance-date-utils";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { TableSkeleton } from "@/components/ui/loading-skeletons";
import { Progress } from "@/components/ui/progress";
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
import { useAllDirections, useAllFaculties } from "@/lib/api/academic";
import {
  useAttendanceDashboard,
  useAttendanceSummary,
  type AttendanceSummarySort,
} from "@/lib/api/attendance";
import { usePracticeTypes } from "@/lib/api/practice-types";
import type { AttendanceSummaryRow, UUID } from "@/lib/api/types";
import { useAuthStore } from "@/stores/auth";

const PAGE_SIZE = 25;
const ALL = "__all__";

type Filters = {
  faculty_id?: UUID;
  direction_id?: UUID;
  group_id?: UUID;
  practice_type_id?: UUID;
};

/**
 * Monitoring → Amaliyotlar (2026-11-26): FAQAT FAOL (jarayondagi) amaliyotlar.
 * Har bir talaba uchun jarayon foizi — bugungacha bo'lishi kerak bo'lgan majburiy kunlardan
 * nechtasida kelgani (davomat foizi, umumiy amaliyot muddatiga emas). Qator bosilsa —
 * talabaning davomati, bajarilgan ishlari va fayllari (faqat ko'rish).
 */
export function ActivePracticesPanel() {
  const { t } = useTranslation();
  const locale = dateLocale();
  const user = useAuthStore((s) => s.user);
  const facultyLocked = user?.role === "admin" && !!user.faculty_id;

  const [filters, setFilters] = useState<Filters>({});
  const [searchInput, setSearchInput] = useState("");
  const search = useDebounce(searchInput.trim(), 300);
  const [sort, setSort] = useState<AttendanceSummarySort>("percent_asc");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<AttendanceSummaryRow | null>(null);

  useEffect(() => setPage(1), [search]);

  const faculties = useAllFaculties();
  const directions = useAllDirections(
    facultyLocked ? (user?.faculty_id as UUID) : filters.faculty_id,
  );
  const practiceTypes = usePracticeTypes(true);

  const { data, isPending, isFetching, error } = useAttendanceSummary(
    {
      ...filters,
      ...(search ? { search } : {}),
      // Faqat faol amaliyotlar (qoralama/yakunlangan/bekor qilinganlar emas)
      assignment_status: "active",
      sort,
    },
    page,
    PAGE_SIZE,
  );

  // Ko'rsatkichlar (o'rtacha %, chegaradan pastlar) — dashboard hisobi bilan bir xil.
  // Fakultet va amaliyot turi filtri hisobga olinadi (yo'nalish/guruh/qidiruv — faqat jadvalga).
  const kpi = useAttendanceDashboard({
    scope: "active",
    faculty_id: filters.faculty_id,
    practice_type_id: filters.practice_type_id,
  });
  const overall = kpi.data?.overall;

  const setFilter = (patch: Partial<Filters>) => {
    setFilters((f) => ({ ...f, ...patch }));
    setPage(1);
  };
  const hasFilters = !!searchInput.trim() || Object.values(filters).some(Boolean);
  const clear = () => {
    setSearchInput("");
    setFilters({});
    setPage(1);
  };
  const pick = (v: string) => (v === ALL ? undefined : (v as UUID));

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <CardTitle className="text-base font-bold">{t("monitoringPractices.title")}</CardTitle>
            <CardDescription className="text-xs">
              {t("monitoringPractices.description")}
            </CardDescription>
          </div>
          <div className="flex flex-wrap gap-2">
            <div className="rounded-lg border border-border px-4 py-2 text-center">
              <div className="text-xs font-medium text-muted-foreground">
                {t("monitoringPractices.activeCount")}
              </div>
              <div className="text-2xl font-black text-foreground">{data?.total ?? "—"}</div>
            </div>
            <div className="rounded-lg border border-border px-4 py-2 text-center">
              <div className="text-xs font-medium text-muted-foreground">
                {t("monitoringPractices.averagePercent")}
              </div>
              <div className={`text-2xl font-black ${percentTone(overall?.percent)}`}>
                {overall?.percent !== null && overall?.percent !== undefined
                  ? `${overall.percent}%`
                  : "—"}
              </div>
            </div>
            <div className="rounded-lg border border-border px-4 py-2 text-center">
              <div className="flex items-center justify-center gap-1 text-xs font-medium text-muted-foreground">
                {!!overall?.below_threshold && (
                  <AlertTriangle className="h-3.5 w-3.5 text-destructive" aria-hidden />
                )}
                {t("monitoringPractices.belowCount", { n: kpi.data?.threshold ?? 60 })}
              </div>
              <div
                className={`text-2xl font-black ${overall?.below_threshold ? "text-destructive" : "text-foreground"}`}
              >
                {overall?.below_threshold ?? "—"}
              </div>
            </div>
          </div>
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative w-full sm:w-72">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              type="search"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder={t("monitoringPractices.searchPlaceholder")}
              aria-label={t("monitoringPractices.searchPlaceholder")}
              className="pl-9"
            />
          </div>
          {!facultyLocked && (
            <Select
              value={filters.faculty_id ?? ALL}
              onValueChange={(v) =>
                setFilter({ faculty_id: pick(v), direction_id: undefined, group_id: undefined })
              }
            >
              <SelectTrigger className="w-full sm:w-[200px]" aria-label={t("common.faculty")}>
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
          <Select
            value={filters.direction_id ?? ALL}
            onValueChange={(v) => setFilter({ direction_id: pick(v), group_id: undefined })}
          >
            <SelectTrigger className="w-full sm:w-[200px]" aria-label={t("common.direction")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent className="max-h-[300px]">
              <SelectItem value={ALL}>{t("pendingReviews.filters.allDirections")}</SelectItem>
              {(directions.data ?? []).map((d) => (
                <SelectItem key={d.id} value={d.id}>
                  {d.code} · {d.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <div className="w-full sm:w-[180px]">
            <GroupSearchSelect
              value={filters.group_id ?? ""}
              onValueChange={(v) => setFilter({ group_id: v ? (v as UUID) : undefined })}
              directionId={filters.direction_id}
              placeholder={t("pendingReviews.filters.allGroups")}
              noneLabel={t("pendingReviews.filters.allGroups")}
            />
          </div>
          <Select
            value={filters.practice_type_id ?? ALL}
            onValueChange={(v) => setFilter({ practice_type_id: pick(v) })}
          >
            <SelectTrigger className="w-full sm:w-[200px]" aria-label={t("common.practiceType")}>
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
          <Select
            value={sort}
            onValueChange={(v) => {
              setSort(v as AttendanceSummarySort);
              setPage(1);
            }}
          >
            <SelectTrigger
              className="w-full sm:w-[200px]"
              aria-label={t("monitoringPractices.sort")}
            >
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="percent_asc">{t("monitoringPractices.sortLow")}</SelectItem>
              <SelectItem value="percent_desc">{t("monitoringPractices.sortHigh")}</SelectItem>
              <SelectItem value="name">{t("monitoringPractices.sortName")}</SelectItem>
            </SelectContent>
          </Select>
          {hasFilters && (
            <Button variant="ghost" onClick={clear}>
              {t("common.clear")}
            </Button>
          )}
        </div>

        {isPending && <TableSkeleton rows={8} columns={5} />}
        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error.message}</AlertDescription>
          </Alert>
        )}
        {data && data.items.length === 0 && (
          <EmptyState
            icon={Activity}
            title={t("monitoringPractices.emptyTitle")}
            description={t("monitoringPractices.emptyDescription")}
          />
        )}

        {data && data.items.length > 0 && (
          <>
            <div className="rounded-lg border border-border">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t("common.student")}</TableHead>
                    <TableHead className="hidden md:table-cell">{t("common.group")}</TableHead>
                    <TableHead className="hidden lg:table-cell">
                      {t("common.practiceType")}
                    </TableHead>
                    <TableHead className="hidden xl:table-cell">
                      {t("monitoringPractices.object")}
                    </TableHead>
                    <TableHead className="hidden lg:table-cell">{t("common.supervisor")}</TableHead>
                    <TableHead className="w-[170px]">{t("monitoringPractices.progress")}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.items.map((r) => (
                    <TableRow
                      key={r.assignment_id}
                      className="cursor-pointer"
                      onClick={() => setSelected(r)}
                    >
                      <TableCell>
                        <button
                          type="button"
                          className="text-left font-medium hover:text-primary hover:underline"
                          onClick={(e) => {
                            e.stopPropagation();
                            setSelected(r);
                          }}
                        >
                          {r.student_full_name}
                        </button>
                        <div className="font-mono text-xs text-muted-foreground">
                          {r.student_hemis_id ?? "—"}
                        </div>
                      </TableCell>
                      <TableCell className="hidden text-sm md:table-cell">
                        <div>{r.group_name ?? "—"}</div>
                        <div className="max-w-[180px] truncate text-xs text-muted-foreground">
                          {r.faculty_name ?? ""}
                        </div>
                      </TableCell>
                      <TableCell className="hidden text-sm lg:table-cell">
                        <div>{r.practice_type_name ?? "—"}</div>
                        <div className="text-xs text-muted-foreground">
                          {formatTashkentDate(r.start_date, locale)} —{" "}
                          {formatTashkentDate(r.end_date, locale)}
                        </div>
                      </TableCell>
                      <TableCell className="hidden max-w-[200px] truncate text-sm xl:table-cell">
                        {r.organization_name ?? r.area_name ?? "—"}
                      </TableCell>
                      <TableCell className="hidden text-sm lg:table-cell">
                        {r.supervisor_full_name ?? "—"}
                      </TableCell>
                      <TableCell>
                        <div className="flex items-center gap-2">
                          <Progress value={r.attendance_percent ?? 0} className="h-2 flex-1" />
                          <span
                            className={`w-11 text-right text-sm font-bold ${percentTone(r.attendance_percent)}`}
                          >
                            {r.attendance_percent !== null ? `${r.attendance_percent}%` : "—"}
                          </span>
                        </div>
                        <div className="mt-0.5 text-[11px] text-muted-foreground">
                          {t("monitoringPractices.daysShort", {
                            green: r.green_count,
                            red: r.red_count,
                          })}
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
            <ListPagination
              page={page}
              pageSize={PAGE_SIZE}
              total={data.total}
              onPageChange={setPage}
              disabled={isFetching}
            />
          </>
        )}
      </CardContent>

      <StudentPracticeDialog row={selected} onClose={() => setSelected(null)} />
    </Card>
  );
}
