import { CalendarCheck, Search, Users } from "lucide-react";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import { AttendanceSummaryTable } from "@/components/admin/attendance/attendance-summary-table";
import { StudentAttendanceDialog } from "@/components/admin/attendance/student-attendance-dialog";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { TableSkeleton } from "@/components/ui/loading-skeletons";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useDebounce } from "@/hooks/use-debounce";
import { useAcademicYears } from "@/lib/api/academic";
import {
  useAttendanceSummary,
  type AttendanceSummaryFilters,
  type AttendanceSummarySort,
} from "@/lib/api/attendance";
import type { AttendanceSummaryRow, Semester } from "@/lib/api/types";

const PAGE_SIZE = 25;
const ALL_YEARS = "all";
const ALL_SEM = "all";
const EMPTY_IDS: ReadonlySet<string> = new Set<string>();
const noop = () => {};

const SORTS: AttendanceSummarySort[] = ["name", "percent_asc", "percent_desc", "red_desc"];

export function SupervisorAttendancePage() {
  const { t } = useTranslation();
  const { data: academicYears } = useAcademicYears();

  const [search, setSearch] = useState("");
  const debouncedSearch = useDebounce(search.trim(), 350);
  const [sort, setSort] = useState<AttendanceSummarySort>("name");
  const [yearId, setYearId] = useState<string>(ALL_YEARS);
  const [semester, setSemester] = useState<string>(ALL_SEM);
  const [page, setPage] = useState(1);
  const [openRow, setOpenRow] = useState<AttendanceSummaryRow | null>(null);

  const filters: AttendanceSummaryFilters = useMemo(
    () => ({
      search: debouncedSearch || undefined,
      sort,
      academic_year_id: yearId === ALL_YEARS ? undefined : yearId,
      semester: semester === ALL_SEM ? undefined : (semester as Semester),
    }),
    [debouncedSearch, sort, yearId, semester],
  );

  const { data, isPending, isFetching, error } = useAttendanceSummary(filters, page, PAGE_SIZE);
  const rows = data?.items ?? [];

  const resetPage =
    <T,>(set: (v: T) => void) =>
    (v: T) => {
      set(v);
      setPage(1);
    };

  // Dialog ochiq qator jadval yangilansa yangi ma'lumot bilan
  const liveOpenRow = openRow
    ? (rows.find((r) => r.assignment_id === openRow.assignment_id) ?? openRow)
    : null;

  return (
    <div className="container py-8">
      <div className="mx-auto max-w-5xl space-y-4">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-primary/10">
            <CalendarCheck className="h-5 w-5 text-primary" aria-hidden="true" />
          </div>
          <div className="min-w-0">
            <h1 className="text-2xl font-semibold">{t("supervisorAttendance.title")}</h1>
            <p className="text-sm text-muted-foreground">{t("supervisorAttendance.subtitle")}</p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-[200px] flex-1">
            <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
            <Input
              value={search}
              onChange={(e) => resetPage(setSearch)(e.target.value)}
              placeholder={t("supervisorAttendance.searchPlaceholder")}
              className="pl-8"
            />
          </div>

          <Select
            value={sort}
            onValueChange={(v) => resetPage(setSort)(v as AttendanceSummarySort)}
          >
            <SelectTrigger className="w-[180px]">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {SORTS.map((s) => (
                <SelectItem key={s} value={s}>
                  {t(`supervisorAttendance.sort.${s}`)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select value={yearId} onValueChange={resetPage(setYearId)}>
            <SelectTrigger className="w-[160px]">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL_YEARS}>{t("supervisorAttendance.allYears")}</SelectItem>
              {(academicYears ?? []).map((y) => (
                <SelectItem key={y.id} value={y.id}>
                  {y.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select value={semester} onValueChange={resetPage(setSemester)}>
            <SelectTrigger className="w-[150px]">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL_SEM}>{t("supervisorAttendance.allSemesters")}</SelectItem>
              <SelectItem value="fall">{t("supervisorAttendance.semesterFall")}</SelectItem>
              <SelectItem value="spring">{t("supervisorAttendance.semesterSpring")}</SelectItem>
            </SelectContent>
          </Select>
        </div>

        {isPending && !data && <TableSkeleton columns={7} rows={8} />}

        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error.message}</AlertDescription>
          </Alert>
        )}

        {data && rows.length === 0 && (
          <div className="rounded-lg border border-border">
            <EmptyState
              icon={Users}
              title={t("supervisorAttendance.emptyTitle")}
              description={
                debouncedSearch
                  ? t("supervisorAttendance.emptySearch", { q: debouncedSearch })
                  : t("supervisorAttendance.emptyDefault")
              }
            />
          </div>
        )}

        {data && rows.length > 0 && (
          <AttendanceSummaryTable
            rows={rows}
            total={data.total}
            page={page}
            pageSize={PAGE_SIZE}
            isFetching={isFetching}
            onPageChange={setPage}
            onRowClick={setOpenRow}
            selectable={false}
            selectedIds={EMPTY_IDS}
            onToggleRow={noop}
            onToggleAllVisible={noop}
          />
        )}

        <StudentAttendanceDialog row={liveOpenRow} onClose={() => setOpenRow(null)} />
      </div>
    </div>
  );
}
