import { useQuery } from "@tanstack/react-query";

import i18n from "@/i18n";
import { api, downloadFile } from "@/lib/api";
import type { ISODate, ISODateTime, Semester, TaskStatus, UUID } from "@/lib/api/types";
import {
  MONITORING_REFRESH_MS,
  monitoringApiParams,
  type MonitoringFilters,
  type MonitoringSection,
} from "@/lib/monitoring-filters";

/** Monitoring markazi (TZ 2026-12-20): «Topshiriqlar», «Rahbarlar», «Obyektlar» bo'limlari. */
export const monitoringKeys = {
  all: ["monitoring-center"] as const,
  section: (section: MonitoringSection, qs: string) =>
    [...monitoringKeys.all, section, qs] as const,
  taskItems: (qs: string) => [...monitoringKeys.all, "task-items", qs] as const,
};

export type MonitoringCount = { count: number; percent: number | null };

export type TaskCardKey =
  | "given"
  | "not_started"
  | "submitted"
  | "approved"
  | "rejected"
  | "overdue";
export type FunnelKey = "given" | "submitted" | "reviewed" | "accepted";
export type TaskItemKey = TaskCardKey | "submitted_any" | "reviewed";

export type QueueAgeBucket = {
  key: "0_3" | "4_7" | "8_14" | "15_plus";
  min_days: number;
  max_days: number | null;
  tasks: number;
  journals: number;
  analyses: number;
  total: number;
};

export type MonitoringTemplateRow = {
  template_id: UUID;
  title: string;
  course: number | null;
  semester: Semester | null;
  given: number;
  submitted: number;
  rejected: number;
  submitted_percent: number | null;
  rejected_percent: number | null;
};

export type MonitoringFacultyTasksRow = {
  faculty_id: UUID | null;
  faculty_name: string;
  given: number;
  submitted_percent: number | null;
  approved_percent: number | null;
  in_review: number;
  overdue: number;
};

export type MonitoringTasks = {
  today: ISODate;
  filters_summary: string;
  cards: Record<TaskCardKey, MonitoringCount>;
  other_pending: { journals: number; analyses: number };
  funnel: { key: FunnelKey; count: number; percent: number | null; loss: number | null }[];
  queue_age: QueueAgeBucket[];
  weekly: { week_start: ISODate; submitted: number; reviewed: number }[];
  templates: { total: number; min_tasks: number; lowest: MonitoringTemplateRow[] };
  faculties: MonitoringFacultyTasksRow[];
};

export type MonitoringTaskItem = {
  task_id: UUID;
  assignment_id: UUID;
  status: TaskStatus;
  overdue: boolean;
  due_date: ISODate | null;
  submitted_at: ISODateTime | null;
  graded_at: ISODateTime | null;
  template_title: string;
  student_full_name: string;
  group_name: string | null;
  faculty_name: string | null;
  supervisor_full_name: string | null;
};

export type MonitoringTaskItems = {
  items: MonitoringTaskItem[];
  total: number;
  page: number;
  page_size: number;
};

export function useMonitoringTasks(filters: MonitoringFilters, enabled: boolean) {
  const qs = monitoringApiParams(filters).toString();
  return useQuery({
    queryKey: monitoringKeys.section("tasks", qs),
    queryFn: () => api.get(`v1/stats/monitoring/tasks?${qs}`).json<MonitoringTasks>(),
    enabled,
    refetchInterval: MONITORING_REFRESH_MS,
    placeholderData: (prev) => prev,
    staleTime: 60_000,
  });
}

export type TaskItemsQuery = {
  status: TaskItemKey;
  templateId?: UUID;
  page: number;
  pageSize: number;
};

export function useMonitoringTaskItems(filters: MonitoringFilters, query: TaskItemsQuery | null) {
  const qs = query
    ? monitoringApiParams(filters, {
        status: query.status,
        template_id: query.templateId,
        page: query.page,
        page_size: query.pageSize,
      }).toString()
    : "";
  return useQuery({
    queryKey: monitoringKeys.taskItems(qs),
    queryFn: () => api.get(`v1/stats/monitoring/tasks/items?${qs}`).json<MonitoringTaskItems>(),
    enabled: !!query,
    placeholderData: (prev) => prev,
  });
}

/** Server fayl nomini (sana bilan) beradi; bu faqat zaxira nom. */
const EXCEL_FALLBACK: Record<MonitoringSection, string> = {
  tasks: "Topshiriqlar_ijrosi.xlsx",
  supervisors: "Rahbarlar_faolligi.xlsx",
  objects: "Obyektlar_holati.xlsx",
};

export function downloadMonitoringExcel(
  section: MonitoringSection,
  filters: MonitoringFilters,
): Promise<void> {
  const qs = monitoringApiParams(filters).toString();
  return downloadFile(
    `/api/v1/stats/monitoring/${section}/excel${qs ? `?${qs}` : ""}`,
    EXCEL_FALLBACK[section],
    i18n.t("excelReports.downloadError"),
  );
}
