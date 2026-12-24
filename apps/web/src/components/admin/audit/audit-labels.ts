import i18n from "@/i18n";
import type { AuditChange } from "@/lib/api/audit-logs";

/** Kirish yozuvlari — 12 oy saqlanadi, ro'yxatlarda standart holda yashiriladi. */
export const LOGIN_ACTIONS = ["login", "login_failed"] as const;

export const ACTION_LABEL_KEY: Record<string, string> = {
  create: "adminAuditLog.action.create",
  update: "adminAuditLog.action.update",
  delete: "adminAuditLog.action.delete",
  approve: "adminAuditLog.action.approve",
  reject: "adminAuditLog.action.reject",
  override: "adminAuditLog.action.override",
  login_reset: "adminAuditLog.action.loginReset",
  import: "adminAuditLog.action.import",
  export: "adminAuditLog.action.export",
  bulk_update: "adminAuditLog.action.bulkUpdate",
  revert: "adminAuditLog.action.revert",
  grade: "adminAuditLog.action.grade",
  finalize: "adminAuditLog.action.finalize",
  reassign: "adminAuditLog.action.reassign",
  broadcast: "adminAuditLog.action.broadcast",
  device_reset: "adminAuditLog.action.deviceReset",
  device_rebind_auto: "adminAuditLog.action.deviceRebindAuto",
  login: "adminAuditLog.action.login",
  login_failed: "adminAuditLog.action.loginFailed",
  grade_sheet_generated: "adminAuditLog.action.gradeSheetGenerated",
  return: "adminAuditLog.action.return",
  password_change: "adminAuditLog.action.passwordChange",
  password_reset_request: "adminAuditLog.action.passwordResetRequest",
  upload_scan: "adminAuditLog.action.uploadScan",
  confirm_scan: "adminAuditLog.action.confirmScan",
  resubmit: "adminAuditLog.action.resubmit",
  archive: "adminAuditLog.action.archive",
  unarchive: "adminAuditLog.action.unarchive",
  reopen: "adminAuditLog.action.reopen",
  merge: "adminAuditLog.action.merge",
  geo_dismiss: "adminAuditLog.action.geoDismiss",
  geo_restore: "adminAuditLog.action.geoRestore",
  supervisor_reminder: "adminAuditLog.action.supervisorReminder",
  hide: "adminAuditLog.action.hide",
  unhide: "adminAuditLog.action.unhide",
  purge: "adminAuditLog.action.purge",
};

export const ACTION_VARIANT: Record<string, "default" | "secondary" | "destructive" | "outline"> = {
  create: "default",
  update: "secondary",
  delete: "destructive",
  approve: "default",
  reject: "destructive",
  override: "destructive",
  login_reset: "secondary",
  import: "secondary",
  export: "outline",
  bulk_update: "secondary",
  revert: "secondary",
  grade: "default",
  finalize: "default",
  reassign: "default",
  broadcast: "secondary",
  device_reset: "destructive",
  device_rebind_auto: "secondary",
  login: "outline",
  login_failed: "destructive",
  grade_sheet_generated: "outline",
  return: "secondary",
  password_change: "secondary",
  password_reset_request: "outline",
  upload_scan: "secondary",
  confirm_scan: "default",
  resubmit: "secondary",
  archive: "secondary",
  unarchive: "secondary",
  reopen: "secondary",
  merge: "destructive",
  geo_dismiss: "secondary",
  geo_restore: "secondary",
  supervisor_reminder: "outline",
  hide: "outline",
  unhide: "outline",
  purge: "outline",
};

export const ENTITY_LABEL_KEY: Record<string, string> = {
  student: "common.student",
  student_credentials: "adminAuditLog.entity.studentCredentials",
  account: "adminAuditLog.entity.account",
  session: "adminAuditLog.entity.session",
  supervisor: "common.supervisor",
  admin: "adminAuditLog.entity.admin",
  practice_assignment: "adminAuditLog.entity.practiceAssignment",
  practice_application: "adminAuditLog.entity.practiceApplication",
  contract: "adminAuditLog.entity.contract",
  attendance_day: "adminAuditLog.entity.attendanceDay",
  attendance_warnings: "adminAuditLog.entity.attendanceWarnings",
  task: "adminAuditLog.entity.task",
  task_template: "adminAuditLog.entity.taskTemplate",
  journal_entry: "adminAuditLog.entity.journalEntry",
  lesson_analysis: "adminAuditLog.entity.lessonAnalysis",
  final_report: "adminAuditLog.entity.finalReport",
  grade_sheet: "adminAuditLog.entity.gradeSheet",
  access_restriction: "adminAuditLog.entity.accessRestriction",
  faculty: "common.faculty",
  direction: "common.direction",
  department: "adminAuditLog.entity.department",
  group: "common.group",
  academic_year: "adminAuditLog.entity.academicYear",
  practice_type: "adminAuditLog.entity.practiceType",
  organization: "common.organization",
  area: "common.area",
  contract_template: "adminAuditLog.entity.contractTemplate",
  document: "adminAuditLog.entity.document",
  monitoring: "adminAuditLog.entity.monitoring",
  broadcast: "adminAuditLog.entity.broadcast",
  system_settings: "adminAuditLog.entity.systemSettings",
  database: "adminAuditLog.entity.database",
  audit_log: "adminAuditLog.entity.auditLog",
};

export const ROLE_LABEL_KEY: Record<string, string> = {
  super_admin: "adminAdminSidebar.roles.superAdmin",
  admin: "adminAdminSidebar.roles.admin",
  supervisor: "common.supervisor",
  student: "common.student",
  system: "adminAuditLog.roleSystem",
};

function labelOf(map: Record<string, string>, value: string): string {
  const key = map[value];
  return key ? i18n.t(key) : value;
}

export const actionLabel = (action: string): string => labelOf(ACTION_LABEL_KEY, action);
export const entityLabel = (entity: string): string => labelOf(ENTITY_LABEL_KEY, entity);
export const roleLabel = (role: string): string => labelOf(ROLE_LABEL_KEY, role);

export function isChange(v: unknown): v is AuditChange {
  return !!v && typeof v === "object" && "field" in v;
}

/** Ba'zi eski yozuvlar `old`/`new` kalitlari bilan saqlangan — bir xil ko'rinishga keltiriladi. */
function normalizeChange(c: AuditChange): AuditChange {
  const raw = c as Record<string, unknown>;
  if ("before" in raw || "after" in raw) return c;
  return { ...c, before: raw.old, after: raw.new };
}

/** `metadata_json` dan eski → yangi qiymatlar: `changes` yoki `before`/`after` juftligi. */
export function extractChanges(meta: Record<string, unknown> | null): AuditChange[] {
  if (!meta) return [];
  const changes = meta.changes;
  if (Array.isArray(changes)) {
    return changes
      .filter(isChange)
      .map(normalizeChange)
      .filter((c) => c.before !== undefined || c.after !== undefined);
  }
  const before = meta.before;
  const after = meta.after;
  if (before && after && typeof before === "object" && typeof after === "object") {
    const b = before as Record<string, unknown>;
    const a = after as Record<string, unknown>;
    return Object.keys(a)
      .filter((k) => JSON.stringify(b[k]) !== JSON.stringify(a[k]))
      .map((k) => ({ field: k, before: b[k], after: a[k] }));
  }
  return [];
}

export function affectedOf(meta: Record<string, unknown> | null): {
  n: number | null;
  result: string | null;
} {
  if (!meta) return { n: null, result: null };
  const n = typeof meta.affected_count === "number" ? meta.affected_count : null;
  const result = typeof meta.result === "string" ? meta.result : null;
  return { n, result };
}

export type BulkItem = {
  student?: string;
  ok?: boolean;
  error?: string | null;
  changes?: AuditChange[];
};

/** Ommaviy amal elementlari — faqat talaba/natija ko'rinishidagilar (boshqa `items` xom JSONda qoladi). */
export function bulkItemsOf(meta: Record<string, unknown> | null): BulkItem[] {
  const items = meta?.items;
  if (!Array.isArray(items)) return [];
  return items.filter(
    (i): i is BulkItem =>
      !!i && typeof i === "object" && ("student" in i || "changes" in i || "error" in i),
  );
}
