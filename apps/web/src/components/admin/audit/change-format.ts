import {
  formatTashkentDate,
  formatTashkentDateTime,
} from "@/components/attendance/attendance-date-utils";
import { formatWeekdays } from "@/components/admin/assignments/weekday-picker";
import i18n, { dateLocale } from "@/i18n";

/** Audit/tahrir farqlaridagi maydon nomlari — topilmasa xom nomi ko'rsatiladi. */
const FIELD_KEYS: Record<string, string> = {
  required_weekdays: "auditChanges.fields.requiredWeekdays",
  supervisor_id: "auditChanges.fields.supervisor",
  start_date: "auditChanges.fields.startDate",
  end_date: "auditChanges.fields.endDate",
  semester: "auditChanges.fields.semester",
  status: "auditChanges.fields.status",
  practice_exempt: "practiceExempt.badge",
  organization_id: "auditChanges.fields.organization",
  area_id: "auditChanges.fields.area",
  cancelled_reason: "auditChanges.fields.cancelledReason",
  notes: "auditChanges.fields.notes",
  device_label: "auditChanges.fields.device",
  practice_type_id: "auditChanges.fields.practiceType",
  academic_year_id: "auditChanges.fields.academicYear",
  student_id: "auditChanges.fields.student",
  // Ma'lumotnomalar, shablonlar, profil (2026-12-23)
  name: "auditChanges.fields.name",
  code: "auditChanges.fields.code",
  title: "auditChanges.fields.title",
  description: "auditChanges.fields.description",
  is_active: "auditChanges.fields.isActive",
  due_date: "auditChanges.fields.dueDate",
  points: "auditChanges.fields.points",
  points_earned: "auditChanges.fields.pointsEarned",
  course: "auditChanges.fields.course",
  quantity: "auditChanges.fields.quantity",
  category: "auditChanges.fields.category",
  type: "auditChanges.fields.type",
  kind: "auditChanges.fields.type",
  display_order: "auditChanges.fields.displayOrder",
  faculty_id: "auditChanges.fields.faculty",
  direction_id: "auditChanges.fields.direction",
  department_id: "auditChanges.fields.department",
  group_id: "auditChanges.fields.group",
  template_id: "auditChanges.fields.template",
  email: "auditChanges.fields.email",
  phone: "auditChanges.fields.phone",
  first_name: "auditChanges.fields.firstName",
  last_name: "auditChanges.fields.lastName",
  middle_name: "auditChanges.fields.middleName",
  username: "auditChanges.fields.username",
  region: "auditChanges.fields.region",
  district: "auditChanges.fields.district",
  address_line: "auditChanges.fields.address",
  legal_name: "auditChanges.fields.legalName",
  inn: "auditChanges.fields.inn",
  director_full_name: "auditChanges.fields.directorFullName",
  director_position: "auditChanges.fields.directorPosition",
  website: "auditChanges.fields.website",
  geo_lat: "auditChanges.fields.geoLat",
  geo_lng: "auditChanges.fields.geoLng",
  geo_radius_m: "auditChanges.fields.geoRadius",
  wifi_ssids: "auditChanges.fields.wifiSsids",
  capacity: "auditChanges.fields.capacity",
  work_days: "auditChanges.fields.workDays",
  work_hours: "auditChanges.fields.workHours",
  requires_contract: "auditChanges.fields.requiresContract",
  min_weeks: "auditChanges.fields.minWeeks",
  max_weeks: "auditChanges.fields.maxWeeks",
  object_kind: "auditChanges.fields.objectKind",
  allowed_courses: "auditChanges.fields.allowedCourses",
  allowed_education_forms: "auditChanges.fields.allowedEducationForms",
  grading_rules: "auditChanges.fields.gradingRules",
  html_content: "auditChanges.fields.htmlContent",
  rejection_reason: "auditChanges.fields.rejectionReason",
  reason: "auditChanges.fields.reason",
  task_deadline_extension: "auditChanges.fields.taskDeadlineExtension",
  grading_deadline_override: "auditChanges.fields.gradingDeadlineOverride",
  seasonal_decor_enabled: "auditChanges.fields.seasonalDecorEnabled",
  seasonal_decor_theme: "auditChanges.fields.seasonalDecorTheme",
  seasonal_decor_start: "auditChanges.fields.seasonalDecorStart",
  seasonal_decor_end: "auditChanges.fields.seasonalDecorEnd",
  seasonal_decor_scope: "auditChanges.fields.seasonalDecorScope",
  seasonal_decor_motion: "auditChanges.fields.seasonalDecorMotion",
  seasonal_decor_roles: "auditChanges.fields.seasonalDecorRoles",
  seasonal_decor_student_extended: "auditChanges.fields.seasonalDecorStudentExtended",
  seasonal_decor_user_opt_out: "auditChanges.fields.seasonalDecorUserOptOut",
};

export function fieldLabel(field: string): string {
  const key = FIELD_KEYS[field];
  return key ? i18n.t(key) : field;
}

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;
const ISO_DATETIME = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/;
const SEMESTER_KEYS: Record<string, string> = {
  fall: "common.semesterFall",
  spring: "common.semesterSpring",
};
const STATUS_KEYS: Record<string, string> = {
  draft: "adminAssignments.tabs.draft",
  active: "adminAssignments.tabs.active",
  cancelled: "adminAssignments.tabs.cancelled",
  completed: "adminAssignments.tabs.completed",
  // Topshiriq, kundalik, ariza, shartnoma, davomat holatlari (2026-12-23)
  not_started: "auditChanges.status.notStarted",
  submitted: "auditChanges.status.submitted",
  approved: "auditChanges.status.approved",
  rejected: "auditChanges.status.rejected",
  under_review: "auditChanges.status.underReview",
  revision_required: "auditChanges.status.revisionRequired",
  resubmitted: "auditChanges.status.resubmitted",
  expired: "auditChanges.status.expired",
  archived: "auditChanges.status.archived",
  generated: "auditChanges.status.generated",
  revoked: "auditChanges.status.revoked",
  inactive: "auditChanges.status.inactive",
  pending: "auditChanges.status.pending",
  green: "auditChanges.status.green",
  red: "auditChanges.status.red",
  // Talaba statusi (2026-12-24)
  studying: "studentsStudentsFilters.statusStudying",
  graduated: "studentsStudentsFilters.statusGraduated",
  expelled: "studentsStudentsFilters.statusExpelled",
  academic_leave: "studentsStudentsFilters.statusAcademicLeave",
};

/** Qiymatni odamga tushunarli ko'rinishga keltiradi (hafta kunlari, sanalar, semestr…). */
export function formatChangeValue(field: string, value: unknown, label?: string | null): string {
  if (label) return label;
  if (value === null || value === undefined || value === "") return "—";
  if (field === "required_weekdays" && Array.isArray(value)) {
    return formatWeekdays(value.filter((v): v is number => typeof v === "number"));
  }
  if (typeof value === "string") {
    if (field === "semester" && SEMESTER_KEYS[value]) return i18n.t(SEMESTER_KEYS[value]);
    if (field === "status" && STATUS_KEYS[value]) return i18n.t(STATUS_KEYS[value]);
    if (ISO_DATE.test(value)) return formatTashkentDate(value, dateLocale());
    if (ISO_DATETIME.test(value)) return formatTashkentDateTime(value, dateLocale());
    return value;
  }
  if (typeof value === "boolean") return value ? i18n.t("common.yes") : i18n.t("common.no");
  if (Array.isArray(value)) return value.map((v) => String(v)).join(", ");
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}
