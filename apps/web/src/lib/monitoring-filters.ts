/**
 * Monitoring markazi (TZ «Monitoring kengaytirish», 2026-12-20, §2): «Topshiriqlar»,
 * «Rahbarlar», «Obyektlar» bo'limlarining umumiy filtrlari — URL query'da saqlanadi.
 *
 * Sof funksiyalar (React/aliaslarsiz) — `node --test` bilan tekshiriladi.
 */

export type MonitoringSemester = "fall" | "spring";

export type MonitoringFilters = {
  /** Bo'sh — faol o'quv yili (server aniqlaydi); "all" — barcha yillar; aks holda UUID */
  year?: string;
  semester?: MonitoringSemester;
  /** Fakultet admini uchun e'tiborsiz — server har doim o'z fakultetini qo'llaydi */
  faculty?: string;
  /** Amaliyot turi */
  type?: string;
};

/** Monitoring bo'limlari — tab ochilmaguncha so'rov yuborilmaydi */
export type MonitoringSection = "tasks" | "supervisors" | "objects";

/** URL kalitlari (tab almashganda ham saqlanadi) */
export const MONITORING_FILTER_KEYS = ["year", "semester", "faculty", "type"] as const;

/** Ma'lumot har 120 soniyada yangilanadi (TZ §2) */
export const MONITORING_REFRESH_MS = 120_000;

/** Bo'lim so'rovi faqat o'sha tab ochiq bo'lganda yuboriladi (lazy). */
export function isSectionQueryEnabled(activeTab: string, section: MonitoringSection): boolean {
  return activeTab === section;
}

export function readMonitoringFilters(sp: URLSearchParams): MonitoringFilters {
  const get = (k: string) => sp.get(k) || undefined;
  const semester = sp.get("semester");
  return {
    year: get("year"),
    semester: semester === "fall" || semester === "spring" ? semester : undefined,
    faculty: get("faculty"),
    type: get("type"),
  };
}

/** Filtrni yangilash: bo'sh qiymat kalitni o'chiradi; boshqa parametrlar (tab) saqlanadi. */
export function writeMonitoringFilters(
  sp: URLSearchParams,
  patch: Partial<MonitoringFilters>,
): URLSearchParams {
  const next = new URLSearchParams(sp);
  for (const [k, v] of Object.entries(patch)) {
    if (v) next.set(k, v);
    else next.delete(k);
  }
  return next;
}

/** Faqat monitoring filtrlari (tab almashtirilganda yangi manzilga ko'chiriladi). */
export function pickMonitoringFilters(sp: URLSearchParams): URLSearchParams {
  const out = new URLSearchParams();
  for (const k of MONITORING_FILTER_KEYS) {
    const v = sp.get(k);
    if (v) out.set(k, v);
  }
  return out;
}

/** API parametrlari: `academic_year_id`, `semester`, `faculty_id`, `practice_type_id`. */
export function monitoringApiParams(
  f: MonitoringFilters,
  extra: Record<string, string | number | undefined> = {},
): URLSearchParams {
  const p = new URLSearchParams();
  if (f.year) p.set("academic_year_id", f.year);
  if (f.semester) p.set("semester", f.semester);
  if (f.faculty) p.set("faculty_id", f.faculty);
  if (f.type) p.set("practice_type_id", f.type);
  for (const [k, v] of Object.entries(extra)) {
    if (v !== undefined && v !== "") p.set(k, String(v));
  }
  return p;
}

/** "YYYY-MM-DD" sanadan `days` kun oldingi sana (UTC bo'yicha — vaqt zonasi siljimaydi). */
export function shiftIsoDate(iso: string, days: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() - days);
  return d.toISOString().slice(0, 10);
}

/**
 * Navbat yoshi oralig'i → «Baholanmagan ishlar» sahifasining yuborilgan sana filtri.
 * `min..max` kun kutgan ish = `bugun − max` dan `bugun − min` gacha yuborilgan (ikkalasi ham kiradi).
 */
export function queueAgeRange(
  today: string,
  minDays: number,
  maxDays: number | null,
): { from?: string; to: string } {
  return {
    ...(maxDays !== null ? { from: shiftIsoDate(today, maxDays) } : {}),
    to: shiftIsoDate(today, minDays),
  };
}

export type PendingKindLink = "tasks" | "journals" | "analyses";

/**
 * «Baholanmagan ishlar» havolasi — monitoring bilan bir xil qamrov (`scope=active_completed`)
 * va filtrlar. U sahifada yil bo'sh bo'lsa «barcha yillar», shuning uchun standart holatda
 * faol yil aniq beriladi.
 */
export function pendingReviewsHref(
  f: MonitoringFilters,
  opts: {
    kind: PendingKindLink;
    activeYearId?: string;
    from?: string;
    to?: string;
    facultyLocked?: boolean;
    supervisorId?: string;
  },
): string {
  const p = new URLSearchParams({ kind: opts.kind, scope: "active_completed", sort: "oldest" });
  const year = f.year === "all" ? undefined : (f.year ?? opts.activeYearId);
  if (year) p.set("year", year);
  if (f.semester) p.set("semester", f.semester);
  if (f.faculty && !opts.facultyLocked) p.set("faculty", f.faculty);
  if (f.type) p.set("type", f.type);
  if (opts.supervisorId) p.set("supervisor", opts.supervisorId);
  if (opts.from) p.set("from", opts.from);
  if (opts.to) p.set("to", opts.to);
  return `/admin/pending-reviews?${p}`;
}

/** O'rtacha tekshirish vaqti: 24 soatdan kam — soatda, aks holda kunda (1 xona). */
export function reviewDurationParts(hours: number): { n: number; unit: "hours" | "days" } {
  if (hours < 24) return { n: Math.round(hours * 10) / 10, unit: "hours" };
  return { n: Math.round((hours / 24) * 10) / 10, unit: "days" };
}

/** Tashkilot ma'lumot sifati muammolari (server `organization_quality` bilan bir xil). */
export const ORGANIZATION_ISSUES = [
  "no_geo",
  "large_radius",
  "incomplete_requisites",
  "duplicates",
] as const;
export type OrganizationIssue = (typeof ORGANIZATION_ISSUES)[number];

export function isOrganizationIssue(v: string | null | undefined): v is OrganizationIssue {
  return !!v && (ORGANIZATION_ISSUES as readonly string[]).includes(v);
}

/**
 * Obyektlar katalogi havolasi: «Tuzatish» (`issue`), tashkilot nomi (`search`), hudud,
 * tur yoki «Hududlar» tabi. Katalog bu parametrlarni boshlang'ich filtr sifatida o'qiydi.
 */
export function objectsCatalogHref(
  opts: {
    tab?: "organizations" | "areas";
    issue?: OrganizationIssue;
    search?: string;
    region?: string;
    kind?: string;
  } = {},
): string {
  const p = new URLSearchParams();
  if (opts.tab === "areas") p.set("tab", "areas");
  if (opts.issue) p.set("issue", opts.issue);
  if (opts.search) p.set("search", opts.search);
  if (opts.region) p.set("region", opts.region);
  if (opts.kind) p.set("kind", opts.kind);
  const qs = p.toString();
  return `/admin/objects${qs ? `?${qs}` : ""}`;
}

/** Shartnomalar sahifasi — rasmiy shartnomalar tabi, raqam bo'yicha qidiruv bilan. */
export function contractsHref(number: string): string {
  return `/admin/contracts?${new URLSearchParams({ tab: "official", search: number })}`;
}
