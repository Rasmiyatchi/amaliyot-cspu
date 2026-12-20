import { Loader2, Lock } from "lucide-react";
import { useTranslation } from "react-i18next";

import type { MonitoringFiltersState } from "@/components/admin/monitoring/use-monitoring-filters";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useAcademicYears, useAllFaculties } from "@/lib/api/academic";
import { usePracticeTypes } from "@/lib/api/practice-types";
import type { MonitoringSemester } from "@/lib/monitoring-filters";

const ALL = "__all__";

/** Uch bo'lim uchun bir xil filtr qatori. */
export function MonitoringFiltersBar({
  state,
  fetching = false,
}: {
  state: MonitoringFiltersState;
  fetching?: boolean;
}) {
  const { t } = useTranslation();
  const { filters, setFilters, activeYearId, facultyLocked, lockedFacultyId } = state;
  const academicYears = useAcademicYears();
  const faculties = useAllFaculties();
  const practiceTypes = usePracticeTypes(true);
  const pick = (v: string) => (v === ALL ? undefined : v);

  const lockedFacultyName = faculties.data?.find((f) => f.id === lockedFacultyId)?.name;

  return (
    <div className="flex flex-wrap items-center gap-2">
      <Select
        value={filters.year ?? activeYearId ?? "all"}
        onValueChange={(v) => setFilters({ year: v })}
      >
        <SelectTrigger className="w-full sm:w-[180px]" aria-label={t("common.academicYear")}>
          <SelectValue placeholder={t("common.academicYear")} />
        </SelectTrigger>
        <SelectContent className="max-h-[300px]">
          <SelectItem value="all">{t("pendingReviews.filters.allYears")}</SelectItem>
          {(academicYears.data ?? []).map((y) => (
            <SelectItem key={y.id} value={y.id}>
              {y.is_active ? t("monitoringCenter.filters.activeYear", { name: y.name }) : y.name}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Select
        value={filters.semester ?? ALL}
        onValueChange={(v) => setFilters({ semester: pick(v) as MonitoringSemester | undefined })}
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
      {facultyLocked ? (
        <div
          className="flex h-10 w-full items-center gap-2 rounded-md border border-input bg-muted/40 px-3 text-sm text-muted-foreground sm:w-[240px]"
          title={t("monitoringCenter.filters.facultyLocked")}
        >
          <Lock className="h-3.5 w-3.5 shrink-0" aria-hidden />
          <span className="truncate">{lockedFacultyName ?? t("common.faculty")}</span>
        </div>
      ) : (
        <Select
          value={filters.faculty ?? ALL}
          onValueChange={(v) => setFilters({ faculty: pick(v) })}
        >
          <SelectTrigger className="w-full sm:w-[240px]" aria-label={t("common.faculty")}>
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
      <Select value={filters.type ?? ALL} onValueChange={(v) => setFilters({ type: pick(v) })}>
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
      {fetching && <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />}
    </div>
  );
}

/** Bo'lim ostidagi qamrov izohi (TZ §2). */
export function MonitoringScopeNote({ summary }: { summary?: string }) {
  const { t } = useTranslation();
  return (
    <p className="text-[11px] leading-relaxed text-muted-foreground">
      {t("monitoringCenter.scopeNote")}
      {summary ? <span className="block">{summary}</span> : null}
    </p>
  );
}
