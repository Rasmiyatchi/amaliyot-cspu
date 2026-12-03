import i18n from "@/i18n";
import { downloadFile } from "@/lib/api";
import type { Semester, UUID } from "@/lib/api/types";

/** Monitoring → Tahlil: Excel hisobotlar (2026-12-03). */
export type ExcelReportKind = "leaders" | "general" | "attendance" | "objects" | "faculty-stats";

export interface ExcelReportFilters {
  /** Bo'sh — faol o'quv yili; "all" — barcha yillar */
  academic_year_id?: UUID | "all";
  semester?: Semester;
  faculty_id?: UUID;
  course?: number;
  practice_type_id?: UUID;
}

/** Server fayl nomini (sana bilan) beradi; bu faqat zaxira nom. */
const FALLBACK_NAMES: Record<ExcelReportKind, string> = {
  leaders: "Rahbarlar_hisoboti.xlsx",
  general: "Umumiy_hisobot.xlsx",
  attendance: "Davomat_hisoboti.xlsx",
  objects: "Obyektlar_hisoboti.xlsx",
  "faculty-stats": "Fakultet_statistika.xlsx",
};

export function excelReportUrl(kind: ExcelReportKind, filters: ExcelReportFilters = {}): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
  }
  const qs = params.toString();
  return `/api/v1/reports/${kind}/excel${qs ? `?${qs}` : ""}`;
}

export function downloadExcelReport(
  kind: ExcelReportKind,
  filters: ExcelReportFilters = {},
): Promise<void> {
  return downloadFile(
    excelReportUrl(kind, filters),
    FALLBACK_NAMES[kind],
    i18n.t("excelReports.downloadError"),
  );
}
