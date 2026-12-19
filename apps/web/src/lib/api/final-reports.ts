import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type { Attachment } from "@/lib/api/uploads";
import type { ISODate, Semester, UUID } from "@/lib/api/types";

export type FinalReportStatus = "draft" | "submitted" | "approved" | "rejected";

/** Almashtirilgan oldingi variant (fayl diskda saqlanadi, hech narsa o'chirilmaydi). */
export type ReportPreviousFile = {
  file_attachment: Attachment;
  title: string;
  status: FinalReportStatus | null;
  reviewer_note: string | null;
  reviewed_at: string | null;
  replaced_at: string;
};

export type FinalReport = {
  id: UUID;
  assignment_id: UUID;
  student_full_name: string | null;
  group_name: string | null;
  practice_type_name: string | null;
  final_grade: number | null;
  credit_earned: boolean | null;
  title: string;
  file_attachment: Attachment;
  status: FinalReportStatus;
  reviewer_id: UUID | null;
  reviewer_name: string | null;
  reviewer_note: string | null;
  submitted_at: string | null;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
  /** Faqat admin va rahbarga; talabaga `null` (faqat soni). Eski backend bermasligi mumkin. */
  previous_files?: ReportPreviousFile[] | null;
  previous_files_count?: number;
  /** Biriktirish holati — «Qayta ishlashga qaytarish» tugmasi uchun */
  assignment_status?: "draft" | "active" | "completed" | "cancelled" | null;
  /** Biriktirish semestri: kuzgi biriktirish hisoboti — «Kuzgi semestr hisoboti» */
  assignment_semester?: Semester | null;
};

/** Talaba hisobot yuklay oladimi va qachongacha (2026-12-20). */
export type FinalReportWindow = {
  can_submit: boolean;
  /** Yuklab bo'lmasa — sababi (backend matni, o'zbekcha) */
  reason: string | null;
  /** Faqat qaytarilgan hisobotni qayta yuklash (muddatdan qat'i nazar) */
  resubmit_only: boolean;
  /** Oxirgi kun: amaliyot tugashi + imtiyozli kunlar; cheklov o'chiq bo'lsa — null */
  deadline: ISODate | null;
  days_left: number | null;
  grace_days: number | null;
  today: ISODate;
};

export type FinalReportSubmitPayload = {
  title: string;
  file_attachment: Attachment;
};

export type FinalReportReviewPayload = {
  approve: boolean;
  note?: string | null;
};

export type FinalReportFilters = {
  academic_year_id?: UUID;
  group_id?: UUID;
  direction_id?: UUID;
  faculty_id?: UUID;
  course?: number;
  search?: string;
  /** Kuzgi / bahorgi semestr hisobotlari (yo'q — hammasi) */
  semester?: Semester;
};

export const finalReportKeys = {
  all: ["final-reports"] as const,
  list: (status?: FinalReportStatus, filters?: FinalReportFilters) =>
    [...finalReportKeys.all, "list", status, filters ?? {}] as const,
  byAssignment: (assignmentId: UUID) =>
    [...finalReportKeys.all, "by-assignment", assignmentId] as const,
  window: (assignmentId: UUID) => [...finalReportKeys.all, "window", assignmentId] as const,
};

export function useFinalReports(status?: FinalReportStatus, filters: FinalReportFilters = {}) {
  return useQuery({
    queryKey: finalReportKeys.list(status, filters),
    queryFn: () => {
      const p = new URLSearchParams();
      if (status) p.set("status_filter", status);
      if (filters.academic_year_id) p.set("academic_year_id", filters.academic_year_id);
      if (filters.group_id) p.set("group_id", filters.group_id);
      if (filters.direction_id) p.set("direction_id", filters.direction_id);
      if (filters.faculty_id) p.set("faculty_id", filters.faculty_id);
      if (filters.course !== undefined) p.set("course", String(filters.course));
      if (filters.search) p.set("search", filters.search);
      if (filters.semester) p.set("semester", filters.semester);
      return api.get(`v1/final-reports?${p}`).json<FinalReport[]>();
    },
  });
}

/** Eski backend'da endpoint yo'q (404) — karta avvalgidek ishlayveradi. */
export function useFinalReportWindow(assignmentId: UUID | null) {
  return useQuery({
    queryKey: assignmentId ? finalReportKeys.window(assignmentId) : [],
    enabled: !!assignmentId,
    retry: false,
    queryFn: () => api.get(`v1/final-reports/window/${assignmentId}`).json<FinalReportWindow>(),
  });
}

export function useFinalReportForAssignment(assignmentId: UUID | null) {
  return useQuery({
    queryKey: assignmentId ? finalReportKeys.byAssignment(assignmentId) : [],
    enabled: !!assignmentId,
    queryFn: () =>
      api
        .get(`v1/final-reports/by-assignment/${assignmentId}`)
        .json<FinalReport | null>(),
  });
}

export function useSubmitFinalReport() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      assignmentId,
      data,
    }: {
      assignmentId: UUID;
      data: FinalReportSubmitPayload;
    }) =>
      api
        .post(`v1/final-reports/by-assignment/${assignmentId}`, { json: data })
        .json<FinalReport>(),
    onSuccess: () => qc.invalidateQueries({ queryKey: finalReportKeys.all }),
  });
}

export function useReviewFinalReport() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: UUID; data: FinalReportReviewPayload }) =>
      api.post(`v1/final-reports/${id}/review`, { json: data }).json<FinalReport>(),
    onSuccess: () => qc.invalidateQueries({ queryKey: finalReportKeys.all }),
  });
}

export function useRevertFinalReport() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: UUID) => api.post(`v1/final-reports/${id}/revert`).json<FinalReport>(),
    onSuccess: () => qc.invalidateQueries({ queryKey: finalReportKeys.all }),
  });
}

/** Tasdiqlangan hisobotni sabab bilan qayta ishlashga qaytarish (rahbar / admin). */
export function useReturnFinalReport() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, reason }: { id: UUID; reason: string }) =>
      api.post(`v1/final-reports/${id}/return`, { json: { reason } }).json<FinalReport>(),
    onSuccess: () => qc.invalidateQueries({ queryKey: finalReportKeys.all }),
  });
}

// Talaba o'z hisobotini faqat "Kutilmoqda" (submitted) holatida o'chiradi (TZ item 12).
export function useDeleteFinalReport() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: UUID) => api.delete(`v1/final-reports/${id}`).then(() => undefined),
    onSuccess: () => qc.invalidateQueries({ queryKey: finalReportKeys.all }),
  });
}
