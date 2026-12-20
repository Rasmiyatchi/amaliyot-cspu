import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import i18n from "@/i18n";
import { api, downloadFile } from "@/lib/api";
import type {
  ContractStatus,
  ISODate,
  ISODateTime,
  OrganizationKind,
  Semester,
  TaskStatus,
  UUID,
} from "@/lib/api/types";
import {
  MONITORING_REFRESH_MS,
  monitoringApiParams,
  type MonitoringFilters,
  type MonitoringSection,
  type OrganizationIssue,
} from "@/lib/monitoring-filters";

/** Monitoring markazi (TZ 2026-12-20): «Topshiriqlar», «Rahbarlar», «Obyektlar» bo'limlari. */
export const monitoringKeys = {
  all: ["monitoring-center"] as const,
  section: (section: MonitoringSection, qs: string) =>
    [...monitoringKeys.all, section, qs] as const,
  taskItems: (qs: string) => [...monitoringKeys.all, "task-items", qs] as const,
  objectItems: (qs: string) => [...monitoringKeys.all, "object-items", qs] as const,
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

// ─── Rahbarlar faolligi (TZ 3.2) ─────────────────────────────────────────────

export type SupervisorStatus = "active" | "slow" | "inactive";
export type SupervisorLoad = "0" | "1_5" | "6_10" | "11_15" | "16_20" | "20_plus" | "with";
export type SupervisorSort =
  | "status"
  | "name"
  | "students"
  | "pending"
  | "oldest"
  | "review"
  | "last_seen"
  | "attendance"
  | "final_reports";

export type MonitoringSupervisorRow = {
  supervisor_id: UUID;
  user_id: UUID;
  full_name: string;
  faculty_name: string | null;
  department_name: string | null;
  students: number;
  capacity: number | null;
  /** Topshiriq + kundalik + dars tahlili */
  pending: number;
  pending_tasks: number;
  pending_journals: number;
  pending_analyses: number;
  pending_final_reports: number;
  oldest_days: number | null;
  avg_review_hours: number | null;
  reviewed_30d: number;
  last_review_at: ISODateTime | null;
  review_days: number | null;
  /** Parol bilan kirish yoki sessiya yangilanishi — qaysi biri keyin */
  last_seen_at: ISODateTime | null;
  seen_days: number | null;
  attendance_percent: number | null;
  status: SupervisorStatus;
};

export type MonitoringSupervisors = {
  today: ISODate;
  filters_summary: string;
  thresholds: { active_days: number; inactive_days: number; review_window_days: number };
  cards: {
    supervisors: number;
    with_students: number;
    without_students: number;
    avg_load: number | null;
    avg_review_hours: number | null;
    reviewed_30d: number;
  };
  statuses: Record<SupervisorStatus, number>;
  load_buckets: {
    key: Exclude<SupervisorLoad, "with">;
    min: number;
    max: number | null;
    count: number;
  }[];
  items: MonitoringSupervisorRow[];
  total: number;
  page: number;
  page_size: number;
};

export type SupervisorTableQuery = {
  q?: string;
  status?: SupervisorStatus;
  load?: SupervisorLoad;
  sort: SupervisorSort;
  dir: "asc" | "desc";
  page: number;
  pageSize: number;
};

export function useMonitoringSupervisors(
  filters: MonitoringFilters,
  table: SupervisorTableQuery,
  enabled: boolean,
) {
  const qs = monitoringApiParams(filters, {
    q: table.q,
    status: table.status,
    load: table.load,
    sort: table.sort,
    dir: table.dir,
    page: table.page,
    page_size: table.pageSize,
  }).toString();
  return useQuery({
    queryKey: monitoringKeys.section("supervisors", qs),
    queryFn: () => api.get(`v1/stats/monitoring/supervisors?${qs}`).json<MonitoringSupervisors>(),
    enabled,
    refetchInterval: MONITORING_REFRESH_MS,
    placeholderData: (prev) => prev,
    staleTime: 60_000,
  });
}

export type ReminderSkipReason = "not_in_scope" | "no_pending" | "already_today";

export type ReminderResult = {
  sent: { supervisor_id: UUID; full_name: string; pending: number; oldest_days: number }[];
  skipped: { supervisor_id: UUID; full_name: string | null; reason: ReminderSkipReason }[];
};

/** «Eslatma yuborish» — faqat bildirishnoma (har rahbarga kuniga bir marta). */
export function useRemindSupervisors(filters: MonitoringFilters) {
  const qc = useQueryClient();
  const qs = monitoringApiParams(filters).toString();
  return useMutation({
    mutationFn: (supervisorIds: UUID[]) =>
      api
        .post(`v1/stats/monitoring/supervisors/remind?${qs}`, {
          json: { supervisor_ids: supervisorIds },
        })
        .json<ReminderResult>(),
    onSuccess: () => qc.invalidateQueries({ queryKey: monitoringKeys.all }),
  });
}

// ─── Obyektlar holati (TZ 3.3) ───────────────────────────────────────────────

export type OccupancyKey = "empty" | "p1_49" | "p50_79" | "p80_99" | "full" | "unset";
export type RequisiteField =
  | "inn"
  | "bank_name"
  | "bank_account"
  | "bank_mfo"
  | "director_full_name";
export type ObjectItemKey =
  | "all"
  | "with_students"
  | OccupancyKey
  | OrganizationIssue
  | "low_attendance";

export type MonitoringObjectRow = {
  organization_id: UUID;
  name: string;
  kind: OrganizationKind;
  region: string;
  district: string | null;
  students: number;
  capacity: number | null;
  occupancy: OccupancyKey;
  occupancy_percent: number | null;
  has_geo: boolean;
  geo_radius_m: number | null;
  missing_requisites: RequisiteField[];
  issues: OrganizationIssue[];
  attendance_percent: number | null;
  /** Davomati hisoblangan talabalar soni */
  attendance_students: number;
};

export type MonitoringRegionCounts = { organizations: number; students: number; empty: number };

export type MonitoringRegionRow = MonitoringRegionCounts & {
  region: string;
  districts: (MonitoringRegionCounts & { district: string | null })[];
};

export type MonitoringContractEnding = {
  contract_id: UUID;
  number: string;
  organization_id: UUID;
  organization_name: string;
  start_date: ISODate;
  end_date: ISODate;
  days_left: number;
  status: Extract<ContractStatus, "generated" | "active">;
  students: number;
};

export type MonitoringObjects = {
  today: ISODate;
  filters_summary: string;
  thresholds: {
    large_radius_m: number;
    min_attendance_students: number;
    contract_ending_days: number;
  };
  cards: {
    organizations: number;
    with_students: number;
    empty: number;
    full: number;
    areas: number;
    areas_with_students: number;
    students: number;
  };
  occupancy: { key: OccupancyKey; count: number }[];
  quality: Record<OrganizationIssue, number> & {
    duplicate_groups: number;
    missing_requisites: Record<RequisiteField, number>;
  };
  low_attendance: MonitoringObjectRow[];
  low_attendance_total: number;
  regions: MonitoringRegionRow[];
  kinds: {
    kind: OrganizationKind;
    organizations: number;
    students: number;
    empty: number;
    full: number;
  }[];
  contracts_ending: MonitoringContractEnding[];
};

export type MonitoringObjectItems = {
  items: MonitoringObjectRow[];
  total: number;
  page: number;
  page_size: number;
};

export function useMonitoringObjects(filters: MonitoringFilters, enabled: boolean) {
  const qs = monitoringApiParams(filters).toString();
  return useQuery({
    queryKey: monitoringKeys.section("objects", qs),
    queryFn: () => api.get(`v1/stats/monitoring/objects?${qs}`).json<MonitoringObjects>(),
    enabled,
    refetchInterval: MONITORING_REFRESH_MS,
    placeholderData: (prev) => prev,
    staleTime: 60_000,
  });
}

export type ObjectItemsQuery = {
  key: ObjectItemKey;
  kind?: OrganizationKind;
  /** Ko'rsatilmaganlar — `NOT_SPECIFIED` */
  region?: string;
  district?: string;
  page: number;
  pageSize: number;
};

/** Hudud jadvalida viloyati/tumani ko'rsatilmagan tashkilotlar (server `NOT_SPECIFIED`). */
export const NOT_SPECIFIED = "__none__";

export function useMonitoringObjectItems(
  filters: MonitoringFilters,
  query: ObjectItemsQuery | null,
) {
  const qs = query
    ? monitoringApiParams(filters, {
        key: query.key,
        kind: query.kind,
        region: query.region,
        district: query.district,
        page: query.page,
        page_size: query.pageSize,
      }).toString()
    : "";
  return useQuery({
    queryKey: monitoringKeys.objectItems(qs),
    queryFn: () => api.get(`v1/stats/monitoring/objects/items?${qs}`).json<MonitoringObjectItems>(),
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
