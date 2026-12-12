import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useTashkentToday } from "@/components/attendance/use-tashkent-today";
import { api } from "@/lib/api";
import type {
  AssignmentStatus,
  AttendanceApproveRequest,
  AttendanceBulkRangeSetResult,
  AttendanceDay,
  AttendanceDayDetail,
  AttendanceDaySetRequest,
  AttendanceDayStatus,
  AttendanceMarkRedRequest,
  AttendanceOverride,
  AttendanceOverrideRequest,
  AttendanceRangeSetRequest,
  AttendanceRangeSetResult,
  AttendanceRejectRequest,
  AttendanceSummaryRow,
  CheckInRequest,
  GeoRiskFlag,
  ISODate,
  Paginated,
  Semester,
  SuspiciousDaysPage,
  SuspiciousSort,
  SuspiciousState,
  UUID,
} from "@/lib/api/types";

export type AttendanceFilters = {
  assignment_id?: UUID;
  student_id?: UUID;
  status?: AttendanceDayStatus;
  date_from?: ISODate;
  date_to?: ISODate;
  group_id?: UUID;
  direction_id?: UUID;
  faculty_id?: UUID;
  /** Biriktirishning o'quv yili va semestri bo'yicha */
  academic_year_id?: UUID;
  semester?: Semester;
  /** Talaba F.I.SH. / hemis_id / login */
  search?: string;
};

export type AttendanceSummarySort = "name" | "percent_asc" | "percent_desc" | "red_desc";

export type AttendanceSummaryFilters = {
  search?: string;
  faculty_id?: UUID;
  direction_id?: UUID;
  group_id?: UUID;
  academic_year_id?: UUID;
  practice_type_id?: UUID;
  semester?: Semester;
  /** default (server): active + draft */
  assignment_status?: AssignmentStatus;
  include_archived?: boolean;
  sort?: AttendanceSummarySort;
};

/** "Shubhali davomatlar" (soxta GPS kuzatuvi) filtrlari. Sana berilmasa — oxirgi 30 kun. */
export type SuspiciousFilters = {
  date_from?: ISODate;
  date_to?: ISODate;
  faculty_id?: UUID;
  search?: string;
  flag?: GeoRiskFlag;
  state?: SuspiciousState;
  sort?: SuspiciousSort;
};

export const attendanceKeys = {
  all: ["attendance"] as const,
  days: (f: AttendanceFilters, page: number, pageSize: number) =>
    [...attendanceKeys.all, "days", f, page, pageSize] as const,
  day: (id: UUID) => [...attendanceKeys.all, "day", id] as const,
  overrides: (dayId: UUID) => [...attendanceKeys.all, "overrides", dayId] as const,
  /** `day` — Toshkent sanasi: yarim tunda kalit almashadi, kechagi yozuv ko'rsatilmaydi. */
  today: (assignmentId: UUID, day: ISODate) =>
    [...attendanceKeys.all, "today", assignmentId, day] as const,
  summary: (f: AttendanceSummaryFilters, page: number, pageSize: number) =>
    [...attendanceKeys.all, "summary", f, page, pageSize] as const,
  suspicious: (f: SuspiciousFilters, page: number, pageSize: number) =>
    [...attendanceKeys.all, "suspicious", f, page, pageSize] as const,
};

function qs(filters: AttendanceFilters, page: number, pageSize: number): string {
  const p = new URLSearchParams();
  p.set("page", String(page));
  p.set("page_size", String(pageSize));
  if (filters.assignment_id) p.set("assignment_id", filters.assignment_id);
  if (filters.student_id) p.set("student_id", filters.student_id);
  if (filters.status) p.set("status", filters.status);
  if (filters.date_from) p.set("date_from", filters.date_from);
  if (filters.date_to) p.set("date_to", filters.date_to);
  if (filters.group_id) p.set("group_id", filters.group_id);
  if (filters.direction_id) p.set("direction_id", filters.direction_id);
  if (filters.faculty_id) p.set("faculty_id", filters.faculty_id);
  if (filters.academic_year_id) p.set("academic_year_id", filters.academic_year_id);
  if (filters.semester) p.set("semester", filters.semester);
  if (filters.search?.trim()) p.set("search", filters.search.trim());
  return p.toString();
}

function summaryQs(filters: AttendanceSummaryFilters, page: number, pageSize: number): string {
  const p = new URLSearchParams();
  p.set("page", String(page));
  p.set("page_size", String(pageSize));
  if (filters.search?.trim()) p.set("search", filters.search.trim());
  if (filters.faculty_id) p.set("faculty_id", filters.faculty_id);
  if (filters.direction_id) p.set("direction_id", filters.direction_id);
  if (filters.group_id) p.set("group_id", filters.group_id);
  if (filters.academic_year_id) p.set("academic_year_id", filters.academic_year_id);
  if (filters.practice_type_id) p.set("practice_type_id", filters.practice_type_id);
  if (filters.semester) p.set("semester", filters.semester);
  if (filters.assignment_status) p.set("assignment_status", filters.assignment_status);
  if (filters.include_archived) p.set("include_archived", "true");
  if (filters.sort) p.set("sort", filters.sort);
  return p.toString();
}

function suspiciousQs(filters: SuspiciousFilters, page: number, pageSize: number): string {
  const p = new URLSearchParams();
  p.set("page", String(page));
  p.set("page_size", String(pageSize));
  if (filters.date_from) p.set("date_from", filters.date_from);
  if (filters.date_to) p.set("date_to", filters.date_to);
  if (filters.faculty_id) p.set("faculty_id", filters.faculty_id);
  if (filters.search?.trim()) p.set("search", filters.search.trim());
  if (filters.flag) p.set("flag", filters.flag);
  if (filters.state) p.set("state", filters.state);
  if (filters.sort) p.set("sort", filters.sort);
  return p.toString();
}

export function useAttendanceDays(
  filters: AttendanceFilters = {},
  page = 1,
  pageSize = 50,
  options?: { enabled?: boolean },
) {
  return useQuery({
    queryKey: attendanceKeys.days(filters, page, pageSize),
    queryFn: () =>
      api.get(`v1/attendance/days?${qs(filters, page, pageSize)}`).json<Paginated<AttendanceDay>>(),
    placeholderData: (prev) => prev,
    enabled: options?.enabled ?? true,
  });
}

/** A1 — talaba-markazli jamlanma (admin + super_admin). */
export function useAttendanceSummary(
  filters: AttendanceSummaryFilters = {},
  page = 1,
  pageSize = 25,
  options?: { enabled?: boolean },
) {
  return useQuery({
    queryKey: attendanceKeys.summary(filters, page, pageSize),
    queryFn: () =>
      api
        .get(`v1/attendance/summary?${summaryQs(filters, page, pageSize)}`)
        .json<Paginated<AttendanceSummaryRow>>(),
    placeholderData: (prev) => prev,
    enabled: options?.enabled ?? true,
  });
}

/** Davomat dashboardi (2026-11-26): "active" (standart) | "completed" | "active_completed" */
export type AttendanceDashboardScope = "active" | "completed" | "active_completed";

export type AttendanceDashboardFilters = {
  scope?: AttendanceDashboardScope;
  academic_year_id?: UUID;
  semester?: Semester;
  practice_type_id?: UUID;
  faculty_id?: UUID;
};

/** Kesim: fakultet / yo'nalish / guruh / kurs yoki umumiy. `percent` — talaba-amaliyot
 * bugungacha davomat foizlarining oddiy o'rtachasi (boshlanmaganlar kirmaydi). */
export type AttendanceDashboardBucket = {
  id: UUID | null;
  name: string | null;
  code?: string | null;
  course?: number | null;
  faculty_name?: string | null;
  direction_name?: string | null;
  assignments: number;
  students: number;
  measured: number;
  not_started: number;
  percent: number | null;
  below_threshold: number;
  green_days: number;
  expected_days: number;
};

export type AttendanceDashboard = {
  threshold: number;
  overall: AttendanceDashboardBucket;
  faculties: AttendanceDashboardBucket[];
  directions: AttendanceDashboardBucket[];
  groups: AttendanceDashboardBucket[];
  courses: AttendanceDashboardBucket[];
};

export function useAttendanceDashboard(
  filters: AttendanceDashboardFilters = {},
  options?: { enabled?: boolean },
) {
  return useQuery({
    queryKey: [...attendanceKeys.all, "dashboard", filters] as const,
    queryFn: () => {
      const p = new URLSearchParams();
      if (filters.scope) p.set("scope", filters.scope);
      if (filters.academic_year_id) p.set("academic_year_id", filters.academic_year_id);
      if (filters.semester) p.set("semester", filters.semester);
      if (filters.practice_type_id) p.set("practice_type_id", filters.practice_type_id);
      if (filters.faculty_id) p.set("faculty_id", filters.faculty_id);
      return api.get(`v1/attendance/dashboard?${p}`).json<AttendanceDashboard>();
    },
    placeholderData: (prev) => prev,
    enabled: options?.enabled ?? true,
    staleTime: 60_000,
  });
}

export function useAttendanceDay(id: UUID | null) {
  return useQuery({
    queryKey: id ? attendanceKeys.day(id) : [],
    enabled: !!id,
    queryFn: () => api.get(`v1/attendance/days/${id}`).json<AttendanceDayDetail>(),
  });
}

export function useAttendanceOverrides(dayId: UUID | null) {
  return useQuery({
    queryKey: dayId ? attendanceKeys.overrides(dayId) : [],
    enabled: !!dayId,
    queryFn: () => api.get(`v1/attendance/days/${dayId}/overrides`).json<AttendanceOverride[]>(),
  });
}

export function useMarkRed() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ assignmentId, data }: { assignmentId: UUID; data: AttendanceMarkRedRequest }) =>
      api
        .post(`v1/attendance/assignments/${assignmentId}/mark-red`, { json: data })
        .json<AttendanceDayDetail>(),
    onSuccess: () => qc.invalidateQueries({ queryKey: attendanceKeys.all }),
  });
}

export function useApproveDay() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: UUID; data: AttendanceApproveRequest }) =>
      api.post(`v1/attendance/days/${id}/approve`, { json: data }).json<AttendanceDayDetail>(),
    onSuccess: () => qc.invalidateQueries({ queryKey: attendanceKeys.all }),
  });
}

export function useRejectDay() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: UUID; data: AttendanceRejectRequest }) =>
      api.post(`v1/attendance/days/${id}/reject`, { json: data }).json<AttendanceDayDetail>(),
    onSuccess: () => qc.invalidateQueries({ queryKey: attendanceKeys.all }),
  });
}

export function useOverrideDay() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: UUID; data: AttendanceOverrideRequest }) =>
      api.post(`v1/attendance/days/${id}/override`, { json: data }).json<AttendanceDayDetail>(),
    onSuccess: () => qc.invalidateQueries({ queryKey: attendanceKeys.all }),
  });
}

/** A3 — sana bo'yicha bitta kunni yaratish/yangilash (super_admin). Kelajak sana = oldindan tasdiq. */
export function useSetAttendanceDay() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      assignmentId,
      day,
      data,
    }: {
      assignmentId: UUID;
      day: ISODate;
      data: AttendanceDaySetRequest;
    }) =>
      api
        .put(`v1/attendance/assignments/${assignmentId}/days/${day}`, { json: data })
        .json<AttendanceDayDetail>(),
    onSuccess: () => qc.invalidateQueries({ queryKey: attendanceKeys.all }),
  });
}

/** Soxta GPS belgilari bor kunlar (kuzatuv) — admin va super_admin. */
export function useSuspiciousDays(filters: SuspiciousFilters = {}, page = 1, pageSize = 25) {
  return useQuery({
    queryKey: attendanceKeys.suspicious(filters, page, pageSize),
    queryFn: () =>
      api
        .get(`v1/attendance/suspicious?${suspiciousQs(filters, page, pageSize)}`)
        .json<SuspiciousDaysPage>(),
    placeholderData: (prev) => prev,
  });
}

/** Kunni "shubhasiz" deb belgilash yoki ro'yxatga qaytarish (super_admin). */
export function useSetSuspiciousDismissed() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ dayId, dismissed }: { dayId: UUID; dismissed: boolean }) =>
      dismissed
        ? api.post(`v1/attendance/suspicious/${dayId}/dismiss`)
        : api.delete(`v1/attendance/suspicious/${dayId}/dismiss`),
    onSuccess: () => qc.invalidateQueries({ queryKey: attendanceKeys.all }),
  });
}

/** Xato davomat kunini o'chirish (super_admin) — sabab majburiy; boshqa kunlarga tegmaydi. */
export function useDeleteAttendanceDay() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, reason }: { id: UUID; reason: string }) =>
      api.delete(`v1/attendance/days/${id}?reason=${encodeURIComponent(reason)}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: attendanceKeys.all }),
  });
}

/** A4 — mavjud kunni id bo'yicha yangilash (super_admin). */
export function useUpdateAttendanceDay() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: UUID; data: AttendanceDaySetRequest }) =>
      api.patch(`v1/attendance/days/${id}`, { json: data }).json<AttendanceDayDetail>(),
    onSuccess: () => qc.invalidateQueries({ queryKey: attendanceKeys.all }),
  });
}

/** A5 — bitta biriktirish uchun sana oralig'ini belgilash (super_admin). */
export function useSetAttendanceRange() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ assignmentId, data }: { assignmentId: UUID; data: AttendanceRangeSetRequest }) =>
      api
        .post(`v1/attendance/assignments/${assignmentId}/days/bulk-set`, { json: data })
        .json<AttendanceRangeSetResult>(),
    onSuccess: () => qc.invalidateQueries({ queryKey: attendanceKeys.all }),
  });
}

/** A6 — bir xil oraliqni ko'p biriktirishga belgilash (super_admin, 1..500). */
export function useBulkSetAttendanceRange() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: AttendanceRangeSetRequest & { assignment_ids: UUID[] }) =>
      api.post("v1/attendance/bulk-set-range", { json: data }).json<AttendanceBulkRangeSetResult>(),
    onSuccess: () => qc.invalidateQueries({ queryKey: attendanceKeys.all }),
  });
}

/**
 * Talaba check-in/out: sekin mobil internetda 10 s yetmaydi (server o'tgan kunlarni ham
 * sinxronlaydi). Xato bo'lsa ham (timeout — qayd serverda saqlangan bo'lishi mumkin)
 * davomat qayta yuklanadi, talaba haqiqiy holatni ko'radi.
 */
const STUDENT_ATTENDANCE_TIMEOUT_MS = 30_000;

export function useCheckIn() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ assignmentId, data }: { assignmentId: UUID; data: CheckInRequest }) =>
      api
        .post(`v1/attendance/assignments/${assignmentId}/check-in`, {
          json: data,
          timeout: STUDENT_ATTENDANCE_TIMEOUT_MS,
        })
        .json<AttendanceDayDetail>(),
    onSuccess: () => qc.invalidateQueries({ queryKey: attendanceKeys.all }),
    // Xato toast'ini kechiktirmaslik uchun kutmaymiz
    onError: () => {
      void qc.invalidateQueries({ queryKey: attendanceKeys.all });
    },
  });
}

export function useCheckOut() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ assignmentId, data }: { assignmentId: UUID; data: CheckInRequest }) =>
      api
        .post(`v1/attendance/assignments/${assignmentId}/check-out`, {
          json: data,
          timeout: STUDENT_ATTENDANCE_TIMEOUT_MS,
        })
        .json<AttendanceDayDetail>(),
    onSuccess: () => qc.invalidateQueries({ queryKey: attendanceKeys.all }),
    // Xato toast'ini kechiktirmaslik uchun kutmaymiz
    onError: () => {
      void qc.invalidateQueries({ queryKey: attendanceKeys.all });
    },
  });
}

/** Ochiq qolgan sahifada admin o'zgartirishlari ham ko'rinsin (fon rejimida so'rov yo'q). */
const TODAY_REFRESH_MS = 5 * 60_000;

/**
 * Talabaning bugungi davomati. Kalitda Toshkent sanasi bor — yarim tundan keyin kechagi
 * "yakunlangan" yozuv o'rniga yangi kun yuklanadi; oyna fokusga qaytganda ham yangilanadi.
 */
export function useTodayStatus(assignmentId: UUID | null) {
  const day = useTashkentToday();
  return useQuery({
    queryKey: assignmentId
      ? attendanceKeys.today(assignmentId, day)
      : ([...attendanceKeys.all, "today", "none"] as const),
    enabled: !!assignmentId,
    queryFn: () =>
      api.get(`v1/attendance/assignments/${assignmentId}/today`).json<AttendanceDayDetail | null>(),
    refetchOnWindowFocus: true,
    refetchInterval: TODAY_REFRESH_MS,
  });
}

export function useBulkAttendanceUpdate() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: { day_ids: string[]; status: AttendanceDayStatus; note?: string }) =>
      api
        .post("v1/attendance/bulk-update", { json: data })
        .json<{ updated_count: number; requested_count: number }>(),
    onSuccess: () => qc.invalidateQueries({ queryKey: attendanceKeys.all }),
  });
}
