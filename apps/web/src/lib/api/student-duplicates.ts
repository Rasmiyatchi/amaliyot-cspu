import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api";
import { assignmentKeys } from "@/lib/api/assignments";
import { studentKeys } from "@/lib/api/students";
import type { StudentStatus, UUID } from "@/lib/api/types";

/** Bir xil F.I.Sh.li talabalar (Monitoring → Muammolar, faqat super admin, 2026-11-27). */
export type DuplicateStudent = {
  id: UUID;
  user_id: UUID;
  hemis_id: string;
  username: string;
  last_name: string;
  first_name: string;
  middle_name: string | null;
  full_name: string;
  status: StudentStatus;
  is_active: boolean;
  created_at: string | null;
  last_login_at: string | null;
  email: string | null;
  is_email_verified: boolean;
  phone: string | null;
  avatar_url: string | null;
  group_name: string | null;
  course: number | null;
  faculty_name: string | null;
  assignments: number;
  applications: number;
  inquiries: number;
};

export type DuplicateGroup = { key: string; students: DuplicateStudent[] };

export type StudentMergeResult = {
  primary_id: UUID;
  secondary_id: UUID;
  primary_label: string;
  secondary_label: string;
  /** jadval (yoki jadval.ustun) → ko'chadigan yozuvlar soni */
  moves: Record<string, number>;
  daily_hours_dropped: number;
  fills: string[];
  conflicts: string[];
  can_merge: boolean;
  done: boolean;
};

export const duplicateKeys = {
  all: ["student-duplicates"] as const,
  plan: (primary: UUID, secondary: UUID) =>
    [...duplicateKeys.all, "plan", primary, secondary] as const,
};

export function useStudentDuplicates(enabled: boolean) {
  return useQuery({
    queryKey: duplicateKeys.all,
    enabled,
    queryFn: () => api.get("v1/student-duplicates").json<DuplicateGroup[]>(),
  });
}

/** Reja (dry_run) — hech narsa o'zgarmaydi: nima ko'chadi, to'qnashuvlar. */
export function useMergePlan(primary: UUID | null, secondary: UUID | null) {
  return useQuery({
    queryKey: duplicateKeys.plan(primary ?? "", secondary ?? ""),
    enabled: !!primary && !!secondary && primary !== secondary,
    staleTime: 0,
    queryFn: () =>
      api
        .post("v1/student-duplicates/merge", {
          json: { primary_id: primary, secondary_id: secondary, dry_run: true },
        })
        .json<StudentMergeResult>(),
  });
}

export function useMergeStudents() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: { primary_id: UUID; secondary_id: UUID }) =>
      api
        .post("v1/student-duplicates/merge", { json: { ...data, dry_run: false } })
        .json<StudentMergeResult>(),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: duplicateKeys.all });
      void qc.invalidateQueries({ queryKey: studentKeys.all });
      void qc.invalidateQueries({ queryKey: assignmentKeys.all });
    },
  });
}
