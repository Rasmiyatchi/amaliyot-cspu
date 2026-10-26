import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type { ISODateTime, Paginated, UUID } from "@/lib/api/types";

export type PendingKind = "tasks" | "journals" | "analyses";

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
  faculty_name: string | null;
  practice_type_name: string | null;
  supervisor_full_name: string | null;
};

export type PendingReviewFilters = {
  kind: PendingKind;
  faculty_id?: UUID;
  group_id?: UUID;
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
      if (filters.group_id) p.set("group_id", filters.group_id);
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
