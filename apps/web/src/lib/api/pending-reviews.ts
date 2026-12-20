import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type { ISODate, ISODateTime, Paginated, Semester, UUID } from "@/lib/api/types";

export type PendingKind = "tasks" | "journals" | "analyses";
/** "active" — faqat faol biriktirishlar (standart); "all" — bekor qilingan/arxivlanganlar ham */
export type PendingScope = "active" | "active_completed" | "all";
export type PendingSort = "oldest" | "newest";

export type PendingReviewRow = {
  kind: PendingKind;
  id: UUID;
  title: string;
  submitted_at: ISODateTime | null;
  assignment_id: UUID;
  student_id: UUID;
  student_hemis_id: string;
  student_full_name: string;
  group_name: string | null;
  direction_name?: string | null;
  course?: number | null;
  faculty_name: string | null;
  practice_type_name: string | null;
  supervisor_full_name: string | null;
};

export type PendingReviewFilters = {
  kind: PendingKind;
  faculty_id?: UUID;
  direction_id?: UUID;
  group_id?: UUID;
  course?: number;
  practice_type_id?: UUID;
  supervisor_id?: UUID;
  academic_year_id?: UUID;
  semester?: Semester;
  submitted_from?: ISODate;
  submitted_to?: ISODate;
  scope?: PendingScope;
  sort?: PendingSort;
  search?: string;
};

export const pendingReviewKeys = {
  all: ["pending-reviews"] as const,
  list: (f: PendingReviewFilters, page: number, pageSize: number) =>
    [...pendingReviewKeys.all, f, page, pageSize] as const,
};

export function usePendingReviews(filters: PendingReviewFilters, page = 1, pageSize = 20) {
  return useQuery({
    queryKey: pendingReviewKeys.list(filters, page, pageSize),
    queryFn: () => {
      const p = new URLSearchParams();
      p.set("kind", filters.kind);
      p.set("page", String(page));
      p.set("page_size", String(pageSize));
      if (filters.faculty_id) p.set("faculty_id", filters.faculty_id);
      if (filters.direction_id) p.set("direction_id", filters.direction_id);
      if (filters.group_id) p.set("group_id", filters.group_id);
      if (filters.course !== undefined) p.set("course", String(filters.course));
      if (filters.practice_type_id) p.set("practice_type_id", filters.practice_type_id);
      if (filters.supervisor_id) p.set("supervisor_id", filters.supervisor_id);
      if (filters.academic_year_id) p.set("academic_year_id", filters.academic_year_id);
      if (filters.semester) p.set("semester", filters.semester);
      if (filters.submitted_from) p.set("submitted_from", filters.submitted_from);
      if (filters.submitted_to) p.set("submitted_to", filters.submitted_to);
      if (filters.scope) p.set("scope", filters.scope);
      if (filters.sort) p.set("sort", filters.sort);
      if (filters.search?.trim()) p.set("search", filters.search.trim());
      return api.get(`v1/pending-reviews?${p}`).json<Paginated<PendingReviewRow>>();
    },
    placeholderData: (prev) => prev,
  });
}

/** Ro'yxat qatoridan biriktirish detaliga (baholash oynasiga) havola. */
export function pendingReviewLink(row: PendingReviewRow): string {
  const base = `/admin/assignments?open=${row.assignment_id}`;
  if (row.kind === "tasks") return `${base}&tab=grade&task=${row.id}`;
  return `${base}&tab=${row.kind === "journals" ? "journal" : "analyses"}`;
}
