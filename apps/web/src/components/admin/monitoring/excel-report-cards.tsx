import { Download, FileSpreadsheet, Loader2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useAcademicYears, useAllFaculties } from "@/lib/api/academic";
import { usePracticeTypes } from "@/lib/api/practice-types";
import {
  downloadExcelReport,
  type ExcelReportFilters,
  type ExcelReportKind,
} from "@/lib/api/reports";
import type { Semester, UUID } from "@/lib/api/types";
import { useAuthStore } from "@/stores/auth";

const ALL = "__all__";
const COURSES = [1, 2, 3, 4, 5];

/** Kartochkalar tartibi topshiriq bo'yicha (PDF kartochkasidan keyin). */
const REPORTS: { kind: ExcelReportKind; key: string }[] = [
  { kind: "leaders", key: "leaders" },
  { kind: "general", key: "general" },
  { kind: "attendance", key: "attendance" },
  { kind: "objects", key: "objects" },
  { kind: "faculty-stats", key: "facultyStats" },
];

/**
 * Monitoring → Tahlil: 5 ta Excel hisobot (2026-12-03).
 * Filtrlar (o'quv yili, semestr, amaliyot turi, fakultet, kurs) hamma hisobotga qo'llanadi;
 * fakultet admini uchun fakultet tanlovi yo'q — server baribir faqat o'z fakultetini beradi.
 */
export function ExcelReportCards() {
  const { t } = useTranslation();
  const user = useAuthStore((s) => s.user);
  const facultyLocked = user?.role === "admin" && !!user.faculty_id;

  const academicYears = useAcademicYears();
  const faculties = useAllFaculties();
  const practiceTypes = usePracticeTypes(true);

  const [filters, setFilters] = useState<ExcelReportFilters>({});
  const [yearTouched, setYearTouched] = useState(false);
  const [busy, setBusy] = useState<ExcelReportKind | null>(null);

  // Standart: faol o'quv yili (foydalanuvchi o'zgartirmaguncha)
  const activeYearId = academicYears.data?.find((y) => y.is_active)?.id;
  useEffect(() => {
    if (!yearTouched && activeYearId) {
      setFilters((f) => (f.academic_year_id ? f : { ...f, academic_year_id: activeYearId }));
    }
  }, [activeYearId, yearTouched]);

  const set = (patch: Partial<ExcelReportFilters>) => setFilters((f) => ({ ...f, ...patch }));
  const pick = (v: string) => (v === ALL ? undefined : v);

  const handleDownload = async (kind: ExcelReportKind, title: string) => {
    setBusy(kind);
    try {
      await downloadExcelReport(kind, facultyLocked ? { ...filters, faculty_id: undefined } : filters);
      toast.success(t("excelReports.downloaded", { name: title }));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("excelReports.downloadError"));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="space-y-3">
      <div>
        <h3 className="text-sm font-bold">{t("excelReports.title")}</h3>
        <p className="text-xs text-muted-foreground">{t("excelReports.description")}</p>
      </div>

      {/* Filtrlar — bitta qatorda, kartochkalar ustida */}
      <div className="flex flex-wrap items-center gap-2">
        <Select
          value={filters.academic_year_id ?? "all"}
          onValueChange={(v) => {
            setYearTouched(true);
            set({ academic_year_id: v as UUID | "all" });
          }}
        >
          <SelectTrigger className="w-full sm:w-[170px]" aria-label={t("common.academicYear")}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent className="max-h-[300px]">
            <SelectItem value="all">{t("pendingReviews.filters.allYears")}</SelectItem>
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
        <Select
          value={filters.course ? String(filters.course) : ALL}
          onValueChange={(v) => set({ course: v === ALL ? undefined : Number(v) })}
        >
          <SelectTrigger className="w-full sm:w-[150px]" aria-label={t("common.course")}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>{t("pendingReviews.filters.allCourses")}</SelectItem>
            {COURSES.map((c) => (
              <SelectItem key={c} value={String(c)}>
                {t("excelReports.courseN", { n: c })}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        {REPORTS.map(({ kind, key }) => {
          const title = t(`excelReports.reports.${key}.title`);
          const loading = busy === kind;
          return (
            <div key={kind} className="space-y-3 rounded-lg border border-border/70 bg-card p-4">
              <div className="flex items-center gap-3">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-[#217346]/10 text-[#217346] dark:bg-[#217346]/25 dark:text-emerald-300">
                  <FileSpreadsheet className="h-5 w-5" />
                </div>
                <div className="min-w-0">
                  <h4 className="text-sm font-bold">{title}</h4>
                  <p className="text-xs text-muted-foreground">
                    {t(`excelReports.reports.${key}.description`)}
                  </p>
                </div>
              </div>
              <div className="pt-1">
                <Button
                  onClick={() => void handleDownload(kind, title)}
                  disabled={busy !== null}
                  className="gap-2 bg-[#217346] text-xs font-bold text-white hover:bg-[#1a5c38]"
                >
                  {loading ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Download className="h-4 w-4" />
                  )}
                  {loading ? t("excelReports.preparing") : t("excelReports.download")}
                </Button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
