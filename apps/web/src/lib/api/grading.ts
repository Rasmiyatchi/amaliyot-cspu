import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api";
import { assignmentKeys } from "@/lib/api/assignments";
import { recordKeys } from "@/lib/api/records";
import type { ISODate, PracticeAssignment, UUID } from "@/lib/api/types";

export type CriterionScore = {
  key: string;
  name: string;
  max: number;
  grader: string | null;
  /** Avtomatik hisoblanadi (davomat / topshiriq ballari) — qo'lda kiritilmaydi */
  auto: boolean;
  /** Qo'lda baholanadigan, hali qo'yilmagan mezonlarda null */
  score: number | null;
  /** Avtomatik mezonlar uchun tushuntirish, masalan "72% davomat" */
  detail: string | null;
  /** Baholash muddati o'tgach baholanmagani uchun 0 qo'yilgan (2026-12-23) */
  auto_zero?: boolean;
};

export type GradeBreakdown = {
  assignment_id: UUID;
  practice_type_name: string;
  criteria: CriterionScore[];
  total: number;
  max_total: number;
  min_total: number;
  passed: boolean | null;
  missing_criteria: string[];
  complete: boolean;
  attendance_percent: number | null;
  final_grade: number | null;
  credit_earned: boolean;
  status: string;
  /** Rahbar baholash qulfi (2026-12-23) — qulf faqat amaliyot rahbariga ta'sir qiladi */
  grading_deadline?: ISODate | null;
  grading_deadline_passed?: boolean;
  student_restricted?: boolean;
};

export const gradingKeys = {
  all: ["grading"] as const,
  breakdown: (id: UUID) => [...gradingKeys.all, "breakdown", id] as const,
};

export function useGradeBreakdown(assignmentId: UUID | null) {
  return useQuery({
    queryKey: gradingKeys.breakdown(assignmentId ?? ("" as UUID)),
    queryFn: () =>
      api.get(`v1/grading/assignments/${assignmentId}`).json<GradeBreakdown>(),
    enabled: !!assignmentId,
  });
}

export function useSetCriterionScore(assignmentId: UUID) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: { key: string; score: number }) =>
      api
        .post(`v1/grading/assignments/${assignmentId}/criteria`, { json: payload })
        .json<GradeBreakdown>(),
    onSuccess: (data) => {
      qc.setQueryData(gradingKeys.breakdown(assignmentId), data);
    },
  });
}

export function useFinalizeGrade(assignmentId: UUID) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      api.post(`v1/grading/assignments/${assignmentId}/finalize`).json<GradeBreakdown>(),
    onSuccess: (data) => {
      qc.setQueryData(gradingKeys.breakdown(assignmentId), data);
      // Yakunlash status va final_grade'ni o'zgartiradi — ro'yxatlar va qaydnomalar eskiradi
      void qc.invalidateQueries({ queryKey: assignmentKeys.all });
      void qc.invalidateQueries({ queryKey: recordKeys.all });
    },
  });
}

/**
 * Super Admin: shu talaba uchun rahbar baholash muddatini uzaytirish (2026-12-23);
 * `null` — sozlamadagi muddatga qaytarish.
 */
export function useSetGradingDeadline(assignmentId: UUID) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (deadline: ISODate | null) =>
      api
        .put(`v1/practice-assignments/${assignmentId}/grading-deadline`, { json: { deadline } })
        .json<PracticeAssignment>(),
    onSuccess: (updated) => {
      qc.setQueryData(assignmentKeys.detail(updated.id), updated);
      void qc.invalidateQueries({ queryKey: assignmentKeys.all });
      void qc.invalidateQueries({ queryKey: gradingKeys.breakdown(assignmentId) });
      void qc.invalidateQueries({ queryKey: recordKeys.all });
    },
  });
}

/**
 * Super admin: adashib yakunlangan amaliyotni faolga qaytarish (2026-11-27). Baho, kredit va
 * qo'lda qo'yilgan mezon ballari tozalanadi; davomat va topshiriqlarga tegilmaydi.
 */
export function useReopenAssignment(assignmentId: UUID) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (reason: string) =>
      api
        .post(`v1/practice-assignments/${assignmentId}/reopen`, { json: { reason } })
        .json<PracticeAssignment>(),
    onSuccess: (updated) => {
      qc.setQueryData(assignmentKeys.detail(updated.id), updated);
      void qc.invalidateQueries({ queryKey: assignmentKeys.all });
      void qc.invalidateQueries({ queryKey: gradingKeys.breakdown(assignmentId) });
      void qc.invalidateQueries({ queryKey: recordKeys.all });
    },
  });
}
