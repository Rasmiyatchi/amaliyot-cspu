import { ArrowUpRight, ClipboardCheck, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";

import { GroupSearchSelect } from "@/components/admin/assignments/group-search-select";
import { SupervisorSearchSelect } from "@/components/admin/assignments/supervisor-search-select";
import { ListPagination } from "@/components/admin/students/list-pagination";
import { formatTashkentDateTime } from "@/components/attendance/attendance-date-utils";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { TableSkeleton } from "@/components/ui/loading-skeletons";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useDebounce } from "@/hooks/use-debounce";
import { dateLocale } from "@/i18n";
import { useAcademicYears, useAllDirections, useAllFaculties } from "@/lib/api/academic";
import {
  pendingReviewLink,
  usePendingReviews,
  type PendingKind,
  type PendingReviewFilters,
  type PendingScope,
  type PendingSort,
} from "@/lib/api/pending-reviews";
import { usePracticeTypes } from "@/lib/api/practice-types";
import type { Semester, UUID } from "@/lib/api/types";
import { useAuthStore } from "@/stores/auth";

const PAGE_SIZE = 20;
const ALL = "__all__";
const KINDS: PendingKind[] = ["tasks", "journals", "analyses"];
const COURSES = [1, 2, 3, 4, 5];
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

/** URL'dagi filtr kalitlari — baholashdan orqaga qaytganda filtrlar saqlanib qoladi. */
const FILTER_KEYS = [
  "faculty",
  "direction",
  "course",
  "group",
  "type",
  "supervisor",
  "year",
  "semester",
  "from",
  "to",
  "scope",
  "sort",
  "q",
] as const;

/** `active_completed` — monitoring qamrovi (faol va yakunlangan), monitoringdan o'tilganda. */
function readScope(value: string | null): PendingScope {
  return value === "all" || value === "active_completed" ? value : "active";
}

function readFilters(sp: URLSearchParams): Omit<PendingReviewFilters, "kind"> {
  const get = (k: string) => sp.get(k) || undefined;
  const course = Number(sp.get("course"));
  const semester = sp.get("semester");
  const from = sp.get("from");
  const to = sp.get("to");
  return {
    faculty_id: get("faculty") as UUID | undefined,
    direction_id: get("direction") as UUID | undefined,
    course: COURSES.includes(course) ? course : undefined,
    group_id: get("group") as UUID | undefined,
    practice_type_id: get("type") as UUID | undefined,
    supervisor_id: get("supervisor") as UUID | undefined,
    academic_year_id: get("year") as UUID | undefined,
    semester: semester === "fall" || semester === "spring" ? (semester as Semester) : undefined,
    submitted_from: from && ISO_DATE.test(from) ? from : undefined,
    submitted_to: to && ISO_DATE.test(to) ? to : undefined,
    scope: readScope(sp.get("scope")),
    sort: sp.get("sort") === "newest" ? "newest" : "oldest",
  };
}

/**
 * Baholanmagan (tekshiruvni kutayotgan) ishlar — TZ 2026-10, 2-bo'lim.
 * Bosh sahifa/monitoringdagi son shu sahifaga olib keladi. Har qatordan topshiriqning
 * baholash oynasiga to'g'ridan-to'g'ri o'tiladi.
 *
 * 2026-11-26: kengaytirilgan filtrlar (URL'da saqlanadi), qidiruv va saralash. Standart holatda
 * faqat faol biriktirishlar ishlari ko'rinadi — bosh sahifadagi son bilan bir xil.
 */
export function PendingReviewsPage() {
  const { t } = useTranslation();
  const user = useAuthStore((s) => s.user);
  const facultyLocked = user?.role === "admin" && !!user.faculty_id;
  const [searchParams, setSearchParams] = useSearchParams();

  const initialKind = searchParams.get("kind");
  const kind: PendingKind = KINDS.includes(initialKind as PendingKind)
    ? (initialKind as PendingKind)
    : "tasks";
  const pageParam = Number(searchParams.get("page"));
  const page = Number.isInteger(pageParam) && pageParam > 0 ? pageParam : 1;
  const filters = useMemo(() => readFilters(searchParams), [searchParams]);

  const [searchInput, setSearchInput] = useState(searchParams.get("q") ?? "");
  const search = useDebounce(searchInput.trim(), 300);

  /** URL parametrlarini yangilash; filtr o'zgarsa sahifa 1-ga qaytadi. */
  const update = (changes: Record<string, string | undefined>, resetPage = true) => {
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        for (const [k, v] of Object.entries(changes)) {
          if (v) next.set(k, v);
          else next.delete(k);
        }
        if (resetPage) next.delete("page");
        return next;
      },
      { replace: true },
    );
  };

  // Debounce'dan o'tgan qidiruv matni URL'ga yoziladi
  useEffect(() => {
    if ((searchParams.get("q") ?? "") !== search) update({ q: search || undefined });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- faqat qidiruv o'zgarganda
  }, [search]);

  const faculties = useAllFaculties();
  const directions = useAllDirections(
    facultyLocked ? (user?.faculty_id as UUID) : filters.faculty_id,
  );
  const practiceTypes = usePracticeTypes(true);
  const academicYears = useAcademicYears();

  const dateRangeInvalid =
    !!filters.submitted_from &&
    !!filters.submitted_to &&
    filters.submitted_to < filters.submitted_from;

  const { data, isPending, error, isFetching } = usePendingReviews(
    {
      kind,
      ...filters,
      ...(dateRangeInvalid ? { submitted_from: undefined, submitted_to: undefined } : {}),
      ...(search ? { search } : {}),
    },
    page,
    PAGE_SIZE,
  );

  const hasActiveFilters =
    FILTER_KEYS.some((k) => k !== "scope" && k !== "sort" && !!searchParams.get(k)) ||
    filters.scope !== "active" ||
    filters.sort === "newest";

  const clearFilters = () => {
    setSearchInput("");
    update(Object.fromEntries(FILTER_KEYS.map((k) => [k, undefined])));
  };

  const selectValue = (v: string | undefined) => v ?? ALL;
  const fromSelect = (v: string) => (v === ALL ? undefined : v);

  return (
    <div className="container max-w-6xl py-4 sm:py-8">
      <div className="mb-4 flex items-center gap-3 sm:mb-6">
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-primary/10">
          <ClipboardCheck className="h-5 w-5 text-primary" />
        </div>
        <div className="min-w-0">
          <h1 className="text-xl font-semibold sm:text-2xl">{t("pendingReviews.title")}</h1>
          <p className="text-sm text-muted-foreground">{t("pendingReviews.subtitle")}</p>
        </div>
      </div>

      <Tabs value={kind} onValueChange={(v) => update({ kind: v })} className="mb-4">
        <TabsList className="h-auto flex-wrap">
          {KINDS.map((k) => (
            <TabsTrigger key={k} value={k}>
              {t(`pendingReviews.kinds.${k}`)}
              {kind === k && data ? ` (${data.total})` : ""}
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>

      <div className="mb-4 space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative w-full sm:w-80">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              type="search"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder={t("pendingReviews.searchPlaceholder")}
              aria-label={t("pendingReviews.searchPlaceholder")}
              className="pl-9"
            />
          </div>
          <Select
            value={filters.scope}
            onValueChange={(v) => update({ scope: v === "active" ? undefined : readScope(v) })}
          >
            <SelectTrigger
              className="w-full sm:w-[260px]"
              aria-label={t("pendingReviews.filters.scope")}
            >
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="active">{t("pendingReviews.filters.scopeActive")}</SelectItem>
              <SelectItem value="active_completed">
                {t("pendingReviews.filters.scopeActiveCompleted")}
              </SelectItem>
              <SelectItem value="all">{t("pendingReviews.filters.scopeAll")}</SelectItem>
            </SelectContent>
          </Select>
          <Select
            value={filters.sort}
            onValueChange={(v) =>
              update({ sort: (v as PendingSort) === "newest" ? "newest" : undefined }, false)
            }
          >
            <SelectTrigger
              className="w-full sm:w-[200px]"
              aria-label={t("pendingReviews.filters.sort")}
            >
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="oldest">{t("pendingReviews.filters.sortOldest")}</SelectItem>
              <SelectItem value="newest">{t("pendingReviews.filters.sortNewest")}</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {!facultyLocked && (
            <Select
              value={selectValue(filters.faculty_id)}
              onValueChange={(v) =>
                update({ faculty: fromSelect(v), direction: undefined, group: undefined })
              }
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
          <Select
            value={selectValue(filters.direction_id)}
            onValueChange={(v) => update({ direction: fromSelect(v), group: undefined })}
          >
            <SelectTrigger className="w-full sm:w-[220px]" aria-label={t("common.direction")}>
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
          <Select
            value={filters.course !== undefined ? String(filters.course) : ALL}
            onValueChange={(v) => update({ course: fromSelect(v), group: undefined })}
          >
            <SelectTrigger className="w-full sm:w-[130px]" aria-label={t("common.course")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL}>{t("pendingReviews.filters.allCourses")}</SelectItem>
              {COURSES.map((c) => (
                <SelectItem key={c} value={String(c)}>
                  {t("common.courseN", { n: c })}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <div className="w-full sm:w-[200px]">
            <GroupSearchSelect
              value={filters.group_id ?? ""}
              onValueChange={(v) => update({ group: v || undefined })}
              directionId={filters.direction_id}
              course={filters.course}
              placeholder={t("pendingReviews.filters.allGroups")}
              noneLabel={t("pendingReviews.filters.allGroups")}
            />
          </div>
          <Select
            value={selectValue(filters.practice_type_id)}
            onValueChange={(v) => update({ type: fromSelect(v) })}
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
          <div className="w-full sm:w-[240px]">
            <SupervisorSearchSelect
              value={filters.supervisor_id ?? ""}
              onValueChange={(v) => update({ supervisor: v || undefined })}
              placeholder={t("pendingReviews.filters.allSupervisors")}
              noneLabel={t("pendingReviews.filters.allSupervisors")}
              includeInactive
            />
          </div>
          <Select
            value={selectValue(filters.academic_year_id)}
            onValueChange={(v) => update({ year: fromSelect(v) })}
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
            value={selectValue(filters.semester)}
            onValueChange={(v) => update({ semester: fromSelect(v) })}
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
          <div className="flex w-full items-center gap-1.5 sm:w-auto">
            <Input
              type="date"
              value={filters.submitted_from ?? ""}
              onChange={(e) => update({ from: e.target.value || undefined })}
              className="w-full sm:w-[150px]"
              aria-label={t("pendingReviews.filters.dateFrom")}
              title={t("pendingReviews.filters.dateFrom")}
            />
            <span className="text-muted-foreground">—</span>
            <Input
              type="date"
              value={filters.submitted_to ?? ""}
              onChange={(e) => update({ to: e.target.value || undefined })}
              className="w-full sm:w-[150px]"
              aria-label={t("pendingReviews.filters.dateTo")}
              title={t("pendingReviews.filters.dateTo")}
            />
          </div>
          {hasActiveFilters && (
            <Button variant="ghost" onClick={clearFilters}>
              {t("common.clear")}
            </Button>
          )}
        </div>
        {dateRangeInvalid && (
          <p className="text-xs text-destructive">{t("pendingReviews.filters.dateRangeInvalid")}</p>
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
          icon={ClipboardCheck}
          title={
            hasActiveFilters ? t("pendingReviews.noMatchTitle") : t("pendingReviews.emptyTitle")
          }
          description={
            hasActiveFilters
              ? t("pendingReviews.noMatchDescription")
              : t("pendingReviews.emptyDescription")
          }
          accent="success"
        />
      )}

      {data && data.items.length > 0 && (
        <div className="space-y-3">
          <div className="rounded-lg border border-border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("common.student")}</TableHead>
                  <TableHead className="hidden md:table-cell">{t("common.group")}</TableHead>
                  <TableHead className="hidden lg:table-cell">{t("common.faculty")}</TableHead>
                  <TableHead>{t("pendingReviews.workColumn")}</TableHead>
                  <TableHead className="hidden sm:table-cell">{t("common.supervisor")}</TableHead>
                  <TableHead className="hidden sm:table-cell">
                    {t("pendingReviews.submittedColumn")}
                  </TableHead>
                  <TableHead className="w-[56px]" />
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.items.map((row) => (
                  <TableRow key={`${row.kind}-${row.id}`}>
                    <TableCell>
                      <Link
                        to={pendingReviewLink(row)}
                        className="font-medium hover:text-primary hover:underline"
                      >
                        {row.student_full_name}
                      </Link>
                      <div className="font-mono text-xs text-muted-foreground">
                        {row.student_hemis_id}
                      </div>
                    </TableCell>
                    <TableCell className="hidden text-sm md:table-cell">
                      <div>
                        {row.group_name ?? "—"}
                        {row.course ? (
                          <span className="text-muted-foreground">
                            {" · "}
                            {t("common.courseN", { n: row.course })}
                          </span>
                        ) : null}
                      </div>
                      {row.direction_name && (
                        <div className="max-w-[200px] truncate text-xs text-muted-foreground">
                          {row.direction_name}
                        </div>
                      )}
                    </TableCell>
                    <TableCell className="hidden max-w-[200px] truncate text-sm lg:table-cell">
                      {row.faculty_name ?? "—"}
                    </TableCell>
                    <TableCell className="text-sm">
                      <div className="line-clamp-2 break-words">{row.title}</div>
                      <div className="text-xs text-muted-foreground">{row.practice_type_name}</div>
                    </TableCell>
                    <TableCell className="hidden text-sm sm:table-cell">
                      {row.supervisor_full_name?.trim() || "—"}
                    </TableCell>
                    <TableCell className="hidden text-xs text-muted-foreground sm:table-cell">
                      {row.submitted_at
                        ? formatTashkentDateTime(row.submitted_at, dateLocale())
                        : "—"}
                    </TableCell>
                    <TableCell>
                      <Button
                        asChild
                        size="icon"
                        variant="ghost"
                        className="h-8 w-8"
                        aria-label={t("pendingReviews.open")}
                        title={t("pendingReviews.open")}
                      >
                        <Link to={pendingReviewLink(row)}>
                          <ArrowUpRight className="h-4 w-4" />
                        </Link>
                      </Button>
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
            onPageChange={(p) => update({ page: p > 1 ? String(p) : undefined }, false)}
            disabled={isFetching}
          />
        </div>
      )}
    </div>
  );
}
