import {
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  Download,
  Loader2,
  Pencil,
  Plus,
  Repeat,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";

import { formatTashkentDate } from "@/components/attendance/attendance-date-utils";
import { dateLocale } from "@/i18n";
import { useDebounce } from "@/hooks/use-debounce";

import { AssignmentDetailDialog } from "@/components/admin/assignments/assignment-detail-dialog";
import {
  BulkEditDialog,
  type BulkEditScope,
} from "@/components/admin/assignments/bulk-edit-dialog";
import { AssignmentStatusBadge } from "@/components/admin/assignments/assignment-status-badge";
import { AssignmentWizard } from "@/components/admin/assignments/assignment-wizard";
import { FacetSelect } from "@/components/admin/assignments/facet-select";
import { GroupSearchSelect } from "@/components/admin/assignments/group-search-select";
import { OrganizationSearchSelect } from "@/components/admin/assignments/organization-search-select";
import { ReassignDialog } from "@/components/admin/assignments/reassign-dialog";
import { SupervisorSearchSelect } from "@/components/admin/assignments/supervisor-search-select";
import { OverdueTasksCard } from "@/components/overdue-tasks-card";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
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
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  downloadAssignmentsCsv,
  useAssignment,
  useAssignmentFacets,
  useAssignments,
  type AssignmentFilters,
  type FacetOption,
} from "@/lib/api/assignments";
import { useAcademicYears, useDirections } from "@/lib/api/academic";
import { usePracticeTypes } from "@/lib/api/practice-types";
import type { AssignmentStatus, PracticeAssignment, Semester, UUID } from "@/lib/api/types";

const ALL = "__all__";

const STATUS_TABS: { value: string; labelKey: string }[] = [
  { value: ALL, labelKey: "common.all" },
  { value: "draft", labelKey: "adminAssignments.tabs.draft" },
  { value: "active", labelKey: "adminAssignments.tabs.active" },
  { value: "cancelled", labelKey: "adminAssignments.tabs.cancelled" },
  { value: "completed", labelKey: "adminAssignments.tabs.completed" },
];

const COURSES = [1, 2, 3, 4, 5];

type SelectOption = { id: string; label: string };

/** Tanlangan qiymat facets'da bo'lmasa (joriy kombinatsiyada 0 ta) — "(0)" bilan qo'shiladi,
 * aks holda Select bo'sh ko'rinib qolardi. */
function withSelected(
  options: SelectOption[],
  selectedId: string | undefined,
  selectedName: string | undefined,
): SelectOption[] {
  if (!selectedId || options.some((o) => o.id === selectedId)) return options;
  return [...options, { id: selectedId, label: `${selectedName ?? "—"} (0)` }];
}

export function AssignmentsPage() {
  const { t } = useTranslation();
  const [searchParams, setSearchParams] = useSearchParams();
  const [filters, setFilters] = useState<AssignmentFilters>({});
  const [searchInput, setSearchInput] = useState("");
  const debouncedSearch = useDebounce(searchInput, 300);
  const [page, setPage] = useState(1);
  const [wizardOpen, setWizardOpen] = useState(false);
  const [selected, setSelected] = useState<PracticeAssignment | null>(null);
  // Baholanmagan ro'yxatdan deep-link: ?open=<assignment_id>&tab=grade&task=<task_id>
  const [pendingOpenId, setPendingOpenId] = useState<string | null>(null);
  const [detailInit, setDetailInit] = useState<{ tab?: "tasks" | "grade"; taskId?: string }>({});
  const openQ = useAssignment(pendingOpenId);
  const pageSize = 20;
  // Ommaviy amallar: tanlangan biriktirishlar (sahifalar bo'ylab saqlanadi, filtr o'zgarsa tozalanadi)
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set());
  const [bulkScope, setBulkScope] = useState<BulkEditScope | null>(null);
  const [reassignOpen, setReassignOpen] = useState(false);
  const academicYearsQ = useAcademicYears();
  const directionsQ = useDirections(undefined, 1, 200);

  useEffect(() => {
    setFilters((f) => ({ ...f, search: debouncedSearch || undefined }));
    setPage(1);
  }, [debouncedSearch]);

  // Tashqi havolalar: ⌘K / monitoring "Yangi biriktirish" — ?new=1, holat filtri — ?status=active.
  // Bir marta o'qiladi va URL'dan olib tashlanadi (keyingi tab almashinuvi bilan to'qnashmasin).
  useEffect(() => {
    const openWizard = searchParams.get("new") === "1";
    const statusParam = searchParams.get("status");
    const status = STATUS_TABS.some((tab) => tab.value === statusParam && tab.value !== ALL)
      ? (statusParam as AssignmentStatus)
      : undefined;
    if (!openWizard && !statusParam) return;
    if (openWizard) setWizardOpen(true);
    if (status) {
      setFilters((f) => ({ ...f, status }));
      setPage(1);
    }
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.delete("new");
        next.delete("status");
        return next;
      },
      { replace: true },
    );
  }, [searchParams, setSearchParams]);

  // Baholanmagan ro'yxatdan kelgan deep-link'ni bir marta o'qiymiz
  useEffect(() => {
    const open = searchParams.get("open");
    if (!open) return;
    const tabParam = searchParams.get("tab");
    const taskParam = searchParams.get("task");
    setPendingOpenId(open);
    setDetailInit({
      tab: tabParam === "grade" ? "grade" : "tasks",
      taskId: taskParam ?? undefined,
    });
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.delete("open");
        next.delete("tab");
        next.delete("task");
        return next;
      },
      { replace: true },
    );
  }, [searchParams, setSearchParams]);

  // So'ralgan biriktirish yuklangach — detal oynasini ochamiz
  useEffect(() => {
    if (pendingOpenId && openQ.data && openQ.data.id === pendingOpenId) {
      setSelected(openQ.data);
      setPendingOpenId(null);
    }
  }, [pendingOpenId, openQ.data]);

  const [exporting, setExporting] = useState(false);
  const handleExport = async () => {
    setExporting(true);
    try {
      // Jadvaldagi barcha faol filtrlar (holat, qidiruv, guruh, supervizor...) bilan
      await downloadAssignmentsCsv(filters);
      toast.success(t("common.csvDownloaded"));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("common.error"));
    } finally {
      setExporting(false);
    }
  };

  const { data, isPending, error, isFetching } = useAssignments(filters, page, pageSize);
  const practiceTypes = usePracticeTypes();

  const totalPages = Math.max(1, Math.ceil((data?.total ?? 0) / pageSize));

  const setFilter = (patch: Partial<AssignmentFilters>) => {
    setFilters((f) => ({ ...f, ...patch }));
    setPage(1);
    setSelectedIds(new Set());
  };

  const pageIds = useMemo(() => (data?.items ?? []).map((a) => a.id), [data]);
  const selectedOnPage = pageIds.filter((id) => selectedIds.has(id)).length;
  const allOnPageSelected = pageIds.length > 0 && selectedOnPage === pageIds.length;
  const toggleOne = (id: string) =>
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  const togglePage = (checked: boolean) =>
    setSelectedIds((prev) => {
      const next = new Set(prev);
      for (const id of pageIds) {
        if (checked) next.add(id);
        else next.delete(id);
      }
      return next;
    });

  const openBulkForSelection = () =>
    setBulkScope({
      assignment_ids: [...selectedIds] as UUID[],
      label: t("adminAssignments.bulk.selectedLabel", { n: selectedIds.size }),
    });
  const openBulkForGroup = () => {
    if (!filters.group_id) return;
    setBulkScope({
      group_id: filters.group_id,
      academic_year_id: filters.academic_year_id,
      semester: filters.semester,
      practice_type_id: filters.practice_type_id,
      label: t("adminAssignments.bulk.groupLabel"),
    });
  };

  // "Tozalash" — istalgan filtr (qidiruv ham) faol bo'lsa ko'rinadi; holat tabi saqlanadi
  const hasActiveFilters =
    !!searchInput.trim() ||
    !!filters.practice_type_id ||
    !!filters.organization_id ||
    !!filters.supervisor_id ||
    !!filters.academic_year_id ||
    !!filters.semester ||
    !!filters.direction_id ||
    filters.course !== undefined ||
    !!filters.group_id;

  const clearFilters = () => {
    setSearchInput("");
    setFilters((f) => ({ status: f.status }));
    setPage(1);
  };

  // O'zaro bog'liq filtrlar: biror filtr (yoki qidiruv) faol bo'lsa, qolgan ro'yxatlar faqat
  // shu tanlovga mos HAQIQIY biriktirishlardagi variantlar bilan (soni bilan) ko'rsatiladi.
  // Filtrsiz holatda — avvalgi to'liq qidiruvli ro'yxatlar (butun universitet).
  const facetMode =
    !!filters.search ||
    !!filters.practice_type_id ||
    !!filters.organization_id ||
    !!filters.supervisor_id ||
    !!filters.academic_year_id ||
    !!filters.semester ||
    !!filters.direction_id ||
    filters.course !== undefined ||
    !!filters.group_id;
  const facetsQ = useAssignmentFacets(filters, { enabled: facetMode });
  const facets = facetMode ? facetsQ.data : undefined;
  const facetLoading = facetsQ.isFetching;
  const groupName = (o: FacetOption) =>
    o.course ? `${o.name} · ${t("common.courseN", { n: o.course })}` : o.name;

  // Select'lar uchun: facets bo'lsa — faqat mos variantlar (+ tanlangan qiymat, mos kelmasa ham)
  const typeOptions = facets
    ? withSelected(
        facets.practice_types.map((o) => ({ id: o.id, label: `${o.name} (${o.count})` })),
        filters.practice_type_id,
        (practiceTypes.data ?? []).find((p) => p.id === filters.practice_type_id)?.name,
      )
    : (practiceTypes.data ?? []).map((p) => ({ id: p.id, label: p.name }));
  const directionOptions = facets
    ? withSelected(
        facets.directions.map((o) => ({
          id: o.id,
          label: `${o.code ? `${o.code} · ` : ""}${o.name} (${o.count})`,
        })),
        filters.direction_id,
        (directionsQ.data?.items ?? []).find((d) => d.id === filters.direction_id)?.name,
      )
    : (directionsQ.data?.items ?? []).map((d) => ({ id: d.id, label: `${d.code} · ${d.name}` }));
  const courseOptions = facets
    ? withSelected(
        facets.courses.map((c) => ({
          id: String(c.value),
          label: `${t("common.courseN", { n: c.value })} (${c.count})`,
        })),
        filters.course !== undefined ? String(filters.course) : undefined,
        filters.course !== undefined ? t("common.courseN", { n: filters.course }) : undefined,
      ).sort((a, b) => Number(a.id) - Number(b.id))
    : COURSES.map((c) => ({ id: String(c), label: t("common.courseN", { n: c }) }));

  return (
    <div className="container max-w-7xl py-8">
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-primary/10">
            <ClipboardList className="h-5 w-5 text-primary" />
          </div>
          <div>
            <h1 className="text-2xl font-semibold">{t("adminAssignments.title")}</h1>
            <p className="text-sm text-muted-foreground">
              {t("adminAssignments.subtitle")}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" onClick={() => setReassignOpen(true)}>
            <Repeat className="h-4 w-4" />
            {t("adminAssignments.bulk.reassign")}
          </Button>
          {filters.group_id && (
            <Button variant="outline" onClick={openBulkForGroup}>
              <Pencil className="h-4 w-4" />
              {t("adminAssignments.bulk.editGroup")}
            </Button>
          )}
          <Button variant="outline" onClick={handleExport} disabled={exporting}>
            {exporting ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Download className="h-4 w-4" />
            )}
            {t("adminAssignments.exportCsv")}
          </Button>
          <Button onClick={() => setWizardOpen(true)}>
            <Plus className="h-4 w-4" />
            {t("adminAssignments.newAssignment")}
          </Button>
        </div>
      </div>

      {/* Muddati o'tgan topshiriqlar */}
      <div className="mb-4">
        <OverdueTasksCard />
      </div>

      {/* Status tabs */}
      <Tabs
        value={filters.status ?? ALL}
        onValueChange={(v) =>
          setFilter({ status: v === ALL ? undefined : (v as AssignmentStatus) })
        }
        className="mb-4"
      >
        <TabsList className="h-auto flex-wrap">
          {STATUS_TABS.map((tab) => (
            <TabsTrigger key={tab.value} value={tab.value}>
              {t(tab.labelKey)}
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>

      {/* Filters */}
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Input
          placeholder={t("adminAssignments.searchPlaceholder")}
          aria-label={t("adminAssignments.searchPlaceholder")}
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
          className="w-full sm:w-auto sm:min-w-[240px] sm:max-w-xs sm:flex-1"
        />
        <Select
          value={filters.practice_type_id ?? ALL}
          onValueChange={(v) => setFilter({ practice_type_id: v === ALL ? undefined : v })}
        >
          <SelectTrigger className="w-full sm:w-[220px]" aria-label={t("common.practiceType")}>
            <SelectValue placeholder={t("common.practiceType")} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>{t("adminAssignments.allTypes")}</SelectItem>
            {typeOptions.map((o) => (
              <SelectItem key={o.id} value={o.id}>
                {o.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <div className="w-full sm:w-[220px]">
          {facets ? (
            <FacetSelect
              value={filters.organization_id ?? ""}
              onValueChange={(v) => setFilter({ organization_id: v ? (v as UUID) : undefined })}
              options={facets.organizations}
              loading={facetLoading}
              placeholder={t("adminAssignments.allOrganizations")}
              noneLabel={t("adminAssignments.allOrganizations")}
              searchPlaceholder={t("assignmentsSearchSelect.searchOrganization")}
              emptyText={t("adminAssignments.facets.noMatch")}
            />
          ) : (
            <OrganizationSearchSelect
              value={filters.organization_id ?? ""}
              onValueChange={(v) => setFilter({ organization_id: v ? (v as UUID) : undefined })}
              placeholder={t("adminAssignments.allOrganizations")}
              noneLabel={t("adminAssignments.allOrganizations")}
              includeInactive
            />
          )}
        </div>
        <div className="w-full sm:w-[220px]">
          {facets ? (
            <FacetSelect
              value={filters.supervisor_id ?? ""}
              onValueChange={(v) => setFilter({ supervisor_id: v ? (v as UUID) : undefined })}
              options={facets.supervisors}
              loading={facetLoading}
              placeholder={t("adminAssignments.allSupervisors")}
              noneLabel={t("adminAssignments.allSupervisors")}
              searchPlaceholder={t("assignmentsSearchSelect.searchSupervisor")}
              emptyText={t("adminAssignments.facets.noMatch")}
            />
          ) : (
            <SupervisorSearchSelect
              value={filters.supervisor_id ?? ""}
              onValueChange={(v) => setFilter({ supervisor_id: v ? (v as UUID) : undefined })}
              placeholder={t("adminAssignments.allSupervisors")}
              noneLabel={t("adminAssignments.allSupervisors")}
              includeInactive
            />
          )}
        </div>
        <Select
          value={filters.academic_year_id ?? ALL}
          onValueChange={(v) =>
            setFilter({ academic_year_id: v === ALL ? undefined : (v as UUID) })
          }
        >
          <SelectTrigger className="w-full sm:w-[170px]" aria-label={t("common.academicYear")}>
            <SelectValue placeholder={t("common.academicYear")} />
          </SelectTrigger>
          <SelectContent className="max-h-[300px]">
            <SelectItem value={ALL}>{t("common.allYears")}</SelectItem>
            {(academicYearsQ.data ?? []).map((y) => (
              <SelectItem key={y.id} value={y.id}>
                {y.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select
          value={filters.semester ?? ALL}
          onValueChange={(v) =>
            setFilter({ semester: v === ALL ? undefined : (v as Semester) })
          }
        >
          <SelectTrigger className="w-full sm:w-[180px]" aria-label={t("common.semester")}>
            <SelectValue placeholder={t("common.semester")} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>{t("supervisorStudents.semesters.all")}</SelectItem>
            <SelectItem value="fall">{t("supervisorStudents.semesters.fall")}</SelectItem>
            <SelectItem value="spring">{t("supervisorStudents.semesters.spring")}</SelectItem>
          </SelectContent>
        </Select>
        <Select
          value={filters.direction_id ?? ALL}
          onValueChange={(v) =>
            setFilter({
              direction_id: v === ALL ? undefined : (v as UUID),
              group_id: undefined,
            })
          }
        >
          <SelectTrigger
            className="w-full sm:w-[200px]"
            aria-label={t("adminAssignments.directionPlaceholder")}
          >
            <SelectValue placeholder={t("adminAssignments.directionPlaceholder")} />
          </SelectTrigger>
          <SelectContent className="max-h-[300px]">
            <SelectItem value={ALL}>{t("adminAssignments.allDirections")}</SelectItem>
            {directionOptions.map((o) => (
              <SelectItem key={o.id} value={o.id}>
                {o.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select
          value={filters.course !== undefined ? String(filters.course) : ALL}
          onValueChange={(v) =>
            setFilter({
              course: v === ALL ? undefined : Number(v),
              group_id: undefined,
            })
          }
        >
          <SelectTrigger className="w-full sm:w-[130px]" aria-label={t("common.course")}>
            <SelectValue placeholder={t("common.course")} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>{t("adminAssignments.allCourses")}</SelectItem>
            {courseOptions.map((o) => (
              <SelectItem key={o.id} value={o.id}>
                {o.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <div className="w-full sm:w-[200px]">
          {facets ? (
            <FacetSelect
              value={filters.group_id ?? ""}
              onValueChange={(v) => setFilter({ group_id: v ? (v as UUID) : undefined })}
              options={facets.groups}
              getName={groupName}
              loading={facetLoading}
              placeholder={t("adminAssignments.allGroups")}
              noneLabel={t("adminAssignments.allGroups")}
              searchPlaceholder={t("assignmentsSearchSelect.searchGroup")}
              emptyText={t("adminAssignments.facets.noMatch")}
            />
          ) : (
            <GroupSearchSelect
              value={filters.group_id ?? ""}
              onValueChange={(v) => setFilter({ group_id: v ? (v as UUID) : undefined })}
              directionId={filters.direction_id}
              course={filters.course}
              placeholder={t("adminAssignments.allGroups")}
              noneLabel={t("adminAssignments.allGroups")}
            />
          )}
        </div>
        {hasActiveFilters && (
          <Button variant="ghost" onClick={clearFilters}>
            {t("common.clear")}
          </Button>
        )}
      </div>

      {isPending && !data && <TableSkeleton columns={6} rows={8} />}
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error.message}</AlertDescription>
        </Alert>
      )}

      {selectedIds.size > 0 && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-primary/30 bg-primary/5 px-3 py-2">
          <span className="text-sm font-medium">
            {t("adminAssignments.bulk.selected", { n: selectedIds.size })}
          </span>
          <div className="flex flex-wrap gap-2">
            <Button variant="ghost" size="sm" onClick={() => setSelectedIds(new Set())}>
              {t("common.cancel")}
            </Button>
            <Button variant="outline" size="sm" onClick={() => setReassignOpen(true)}>
              <Repeat className="h-4 w-4" />
              {t("adminAssignments.bulk.reassign")}
            </Button>
            <Button size="sm" onClick={openBulkForSelection}>
              <Pencil className="h-4 w-4" />
              {t("adminAssignments.bulk.edit")}
            </Button>
          </div>
        </div>
      )}

      {data && (
        <>
          <div className="rounded-lg border border-border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="w-[44px]">
                    <input
                      type="checkbox"
                      className="h-4 w-4 cursor-pointer accent-primary"
                      aria-label={t("studentsStudentsTable.selectAllOnPage")}
                      checked={allOnPageSelected}
                      ref={(el) => {
                        if (el) el.indeterminate = selectedOnPage > 0 && !allOnPageSelected;
                      }}
                      disabled={pageIds.length === 0}
                      onChange={(e) => togglePage(e.target.checked)}
                    />
                  </TableHead>
                  <TableHead>{t("common.student")}</TableHead>
                  <TableHead>{t("common.practiceType")}</TableHead>
                  <TableHead>{t("adminAssignments.columns.object")}</TableHead>
                  <TableHead>{t("common.supervisor")}</TableHead>
                  <TableHead className="w-[180px]">{t("adminAssignments.columns.period")}</TableHead>
                  <TableHead className="w-[140px]">{t("common.status")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.items.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={7} className="p-0">
                      <EmptyState
                        icon={ClipboardList}
                        title={t("adminAssignments.emptyTitle")}
                        description={t("adminAssignments.emptyDescription")}
                        accent="primary"
                        compact
                      />
                    </TableCell>
                  </TableRow>
                )}
                {data.items.map((a) => (
                  <TableRow
                    key={a.id}
                    onClick={() => setSelected(a)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        setSelected(a);
                      }
                    }}
                    tabIndex={0}
                    className="cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <TableCell
                      onClick={(e) => e.stopPropagation()}
                      onKeyDown={(e) => e.stopPropagation()}
                    >
                      <input
                        type="checkbox"
                        className="h-4 w-4 cursor-pointer accent-primary"
                        aria-label={t("studentsStudentsTable.selectRowNamed", {
                          name: a.student_full_name,
                        })}
                        checked={selectedIds.has(a.id)}
                        onChange={() => toggleOne(a.id)}
                      />
                    </TableCell>
                    <TableCell>
                      <div className="font-medium">{a.student_full_name}</div>
                      <div className="text-xs text-muted-foreground">
                        {a.student_hemis_id}
                        {a.student_group_name ? ` · ${a.student_group_name}` : ""}
                      </div>
                    </TableCell>
                    <TableCell>
                      <div className="text-sm">{a.practice_type_name}</div>
                      {a.requires_contract && (
                        <Badge variant="outline" className="mt-1 text-xs">
                          {t("adminAssignments.contractBadge")}
                        </Badge>
                      )}
                    </TableCell>
                    <TableCell className="text-sm">
                      {a.organization_name ?? a.area_name ?? "—"}
                    </TableCell>
                    <TableCell className="text-sm">
                      {a.supervisor_full_name ?? (
                        <span className="text-muted-foreground">—</span>
                      )}
                    </TableCell>
                    <TableCell className="text-xs">
                      <div>{formatTashkentDate(a.start_date, dateLocale())}</div>
                      <div className="text-muted-foreground">
                        {formatTashkentDate(a.end_date, dateLocale())}
                      </div>
                    </TableCell>
                    <TableCell>
                      <AssignmentStatusBadge status={a.status} />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>

          {data.total > 0 && (
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-sm text-muted-foreground">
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
                <span className="px-2">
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
        </>
      )}

      <AssignmentWizard open={wizardOpen} onClose={() => setWizardOpen(false)} />
      <BulkEditDialog
        open={!!bulkScope}
        scope={bulkScope}
        onClose={() => setBulkScope(null)}
        onApplied={() => setSelectedIds(new Set())}
      />
      <ReassignDialog
        open={reassignOpen}
        onClose={() => setReassignOpen(false)}
        selectedIds={[...selectedIds] as UUID[]}
        defaults={{
          academic_year_id: filters.academic_year_id,
          semester: filters.semester,
          practice_type_id: filters.practice_type_id,
          group_id: filters.group_id,
        }}
        onApplied={() => setSelectedIds(new Set())}
      />
      <AssignmentDetailDialog
        assignment={selected}
        initialTab={detailInit.tab}
        initialTaskId={detailInit.taskId ?? null}
        onClose={() => {
          setSelected(null);
          setDetailInit({});
        }}
      />
    </div>
  );
}
