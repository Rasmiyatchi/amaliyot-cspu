import type { UserRole } from "@/stores/auth";

/** Backend `FinalReportReturnRequest.reason`: 5–1000 belgi. */
export const RETURN_REASON_MIN = 5;
export const RETURN_REASON_MAX = 1000;

type Returnable = {
  status: string;
  assignment_status?: string | null;
};

/**
 * «Qayta ishlashga qaytarish» tugmasi ko'rinadimi (backend qoidasi bilan bir xil):
 * faqat tasdiqlangan hisobot; rahbar va admin — biriktirish yakunlanmagan bo'lsa,
 * Super Admin — har doim. Ruxsat va doira baribir serverda tekshiriladi.
 */
export function canReturnReport(report: Returnable, role: UserRole | undefined): boolean {
  if (report.status !== "approved" || !role || role === "student") return false;
  if (role === "super_admin") return true;
  return report.assignment_status !== "completed";
}
