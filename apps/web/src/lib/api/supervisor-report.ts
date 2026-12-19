import i18n from "@/i18n";
import { downloadFile } from "@/lib/api";
import type { Semester, UUID } from "@/lib/api/types";

export type SupervisorReportFilters = {
  /** Berilmasa — server faol o'quv yilini oladi; "all" — barcha yillar */
  academic_year_id?: UUID | "all";
  semester?: Semester;
};

/**
 * Supervizorning o'z talabalari bo'yicha yakuniy hisoboti (PDF) — ekrandagi
 * o'quv yili / semestr filtri bilan bir xil.
 */
export async function downloadSupervisorReport(
  filters: SupervisorReportFilters = {},
): Promise<void> {
  const p = new URLSearchParams();
  if (filters.academic_year_id) p.set("academic_year_id", filters.academic_year_id);
  if (filters.semester) p.set("semester", filters.semester);
  const qs = p.toString();
  await downloadFile(
    `/api/v1/supervisors/me/report.pdf${qs ? `?${qs}` : ""}`,
    "amaliyot_hisoboti.pdf",
    i18n.t("apiFiles.reportFailed"),
  );
}

/**
 * Amaliyot rahbarining baholash qaydnomasi (PDF, 2026-11-27): ekrandagi o'quv yili / semestr
 * bo'yicha BARCHA o'z talabalari (baholanmagan — "—") yoki `assignment_id` bilan bitta talaba.
 * TZ 2026-12-17: davomat / topshiriqlar / hisobot ballari, umumiy ball, HEMIS bahosi; pastda
 * amaliyot rahbari va fakultet dekani imzo joylari. Fayl nomi serverdan (Content-Disposition).
 */
export async function downloadSupervisorQaydnoma(
  filters: SupervisorReportFilters & { assignment_id?: UUID } = {},
): Promise<void> {
  const p = new URLSearchParams();
  if (filters.academic_year_id) p.set("academic_year_id", filters.academic_year_id);
  if (filters.semester) p.set("semester", filters.semester);
  if (filters.assignment_id) p.set("assignment_id", filters.assignment_id);
  const qs = p.toString();
  await downloadFile(
    `/api/v1/supervisors/me/qaydnoma.pdf${qs ? `?${qs}` : ""}`,
    "baholash_qaydnomasi.pdf",
    i18n.t("supervisorStudents.qaydnoma.failed"),
  );
}
