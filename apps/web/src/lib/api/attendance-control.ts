import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, downloadFile } from "@/lib/api";
import type { ISODate, ISODateTime, UUID } from "@/lib/api/types";

/** Davomat nazorati (2026-11-26) — faqat Super Admin. Kirish FAQAT tasdiqdan keyin cheklanadi. */
export type AttendanceWarning = {
  assignment_id: UUID;
  student_id: UUID;
  user_id: UUID;
  student_full_name: string;
  student_middle_name?: string | null;
  student_hemis_id: string | null;
  group_name: string | null;
  course: number | null;
  direction_name: string | null;
  faculty_name: string | null;
  practice_type_name: string | null;
  start_date: ISODate;
  end_date: ISODate;
  percent: number;
  green_days: number;
  expected_days: number | null;
  red_count: number;
  /** Shaxsan yoki guruhi orqali amaldagi kirish cheklovi bor */
  restricted: boolean;
  restriction_id: UUID | null;
};

export type AttendanceWarnings = {
  enabled: boolean;
  threshold: number;
  items: AttendanceWarning[];
};

export type AttendanceWarningConfirm = {
  assignment_ids: UUID[];
  message?: string | null;
  ends_at?: ISODateTime | null;
};

export type AttendanceWarningConfirmResult = {
  threshold: number;
  restricted: {
    assignment_id: UUID;
    restriction_id: UUID;
    user_id: UUID;
    student_full_name: string;
    percent: number;
  }[];
  skipped: { assignment_id: UUID; reason: "not_below_threshold" | "already_restricted" }[];
};

export const attendanceControlKeys = {
  all: ["attendance-control"] as const,
  warnings: ["attendance-control", "warnings"] as const,
};

export function useAttendanceWarnings(options?: { enabled?: boolean }) {
  return useQuery({
    queryKey: attendanceControlKeys.warnings,
    queryFn: () => api.get("v1/attendance-control/warnings").json<AttendanceWarnings>(),
    enabled: options?.enabled ?? true,
    staleTime: 60_000,
  });
}

/** Past davomatli talabalar ro'yxati — Excel (F.I.Sh. to'liq, fakultet, yo'nalish, guruh). */
export function downloadAttendanceWarningsExcel(errorFallback: string): Promise<void> {
  return downloadFile(
    "/api/v1/attendance-control/warnings.xlsx",
    "past_davomat.xlsx",
    errorFallback,
  );
}

export function useConfirmAttendanceWarnings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: AttendanceWarningConfirm) =>
      api
        .post("v1/attendance-control/warnings/confirm", { json: data })
        .json<AttendanceWarningConfirmResult>(),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: attendanceControlKeys.all });
      // Kirish cheklovlari ro'yxati ham yangilansin
      qc.invalidateQueries({ queryKey: ["access-restrictions"] });
    },
  });
}
