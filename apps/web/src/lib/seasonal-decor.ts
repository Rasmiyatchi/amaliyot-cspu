/**
 * Mavsumiy bezak (2026-12-24) — sof funksiyalar: React va `@/` importlarisiz, shuning uchun
 * node testlari (`tests/seasonal-decor.test.mjs`) to'g'ridan-to'g'ri import qiladi.
 *
 * Faqat ko'rinish: server `active` ni Toshkent sanasi bo'yicha hisoblaydi, bu yerda faqat
 * rol, foydalanuvchi tanlovi va qulaylik (reduced motion) hisobga olinadi.
 * Yangi mavzu = `SEASONAL_THEMES` ga kalit + yangi qatlam komponenti.
 */

export const SEASONAL_THEMES = ["night", "newyear", "rain", "cloudy", "frost"] as const;
export type SeasonalTheme = (typeof SEASONAL_THEMES)[number];
export type SeasonalScope = "banner" | "page";
export type SeasonalMotion = "off" | "light" | "full";
export const SEASONAL_ROLES = ["student", "supervisor", "admin"] as const;
export type SeasonalRole = (typeof SEASONAL_ROLES)[number];

/** `GET /system-settings/public` → `seasonal_decor` (eski serverda bo'lmasligi mumkin). */
export type SeasonalDecorPublic = {
  active: boolean;
  theme: string;
  scope: string;
  motion: string;
  roles: string[];
  student_extended: boolean;
  user_opt_out: boolean;
  end: string | null;
};

export type ResolvedSeasonalDecor = {
  theme: SeasonalTheme;
  scope: SeasonalScope;
  motion: SeasonalMotion;
  /** Talaba panelining kengaytirilgan bezagi (kartalar, progress, sarlavha, menyu) */
  extended: boolean;
};

export type ResolveSeasonalInput = {
  cfg: SeasonalDecorPublic | null | undefined;
  role: SeasonalRole | null;
  optOut: boolean;
  reducedMotion: boolean;
};

export function isSeasonalTheme(value: unknown): value is SeasonalTheme {
  return typeof value === "string" && (SEASONAL_THEMES as readonly string[]).includes(value);
}

/** Qishki elementlar (sumalak, qor qalpog'i, qorbola, menyu ustidagi qor) — shu mavzularda. */
export function isWinteryTheme(theme: SeasonalTheme): boolean {
  return theme === "night" || theme === "newyear" || theme === "frost";
}

/** Talaba panelidagi qishki elementlar (night, newyear, frost) ko'rinadimi. */
export function hasWinteryExtras(
  decor: ResolvedSeasonalDecor | null | undefined,
): decor is ResolvedSeasonalDecor {
  return !!decor?.extended && isWinteryTheme(decor.theme);
}

/** Talaba panelidagi Yangi yil elementlari (faqat newyear) ko'rinadimi. */
export function hasNewYearExtras(
  decor: ResolvedSeasonalDecor | null | undefined,
): decor is ResolvedSeasonalDecor {
  return !!decor?.extended && decor.theme === "newyear";
}

/** Foydalanuvchi roli → bezak paneli (super admin — admin paneli). */
export function seasonalRoleOf(role: string | null | undefined): SeasonalRole | null {
  if (role === "student" || role === "supervisor") return role;
  if (role === "admin" || role === "super_admin") return "admin";
  return null;
}

export function resolveSeasonalDecor({
  cfg,
  role,
  optOut,
  reducedMotion,
}: ResolveSeasonalInput): ResolvedSeasonalDecor | null {
  if (!cfg?.active || !role) return null;
  if (!Array.isArray(cfg.roles) || !cfg.roles.includes(role)) return null;
  if (cfg.user_opt_out && optOut) return null;
  // "plain" va noma'lum kalitlar — himoya uchun (server faqat 5 ta mavzuni qabul qiladi)
  if (!isSeasonalTheme(cfg.theme)) return null;
  const scope: SeasonalScope = cfg.scope === "banner" ? "banner" : "page";
  const motion: SeasonalMotion = reducedMotion
    ? "off"
    : cfg.motion === "off" || cfg.motion === "light"
      ? cfg.motion
      : "full";
  return {
    theme: cfg.theme,
    scope,
    motion,
    extended: role === "student" && cfg.student_extended === true && scope === "page",
  };
}

const TASHKENT_OFFSET_MS = 5 * 60 * 60 * 1000; // UTC+5, yozgi vaqt yo'q
const DAY_MS = 24 * 60 * 60 * 1000;

/** Toshkent sanasi (yil, oy 1–12, kun). */
export function tashkentDateParts(now: Date): { year: number; month: number; day: number } {
  const shifted = new Date(now.getTime() + TASHKENT_OFFSET_MS);
  return {
    year: shifted.getUTCFullYear(),
    month: shifted.getUTCMonth() + 1,
    day: shifted.getUTCDate(),
  };
}

/** Toshkent sanasi bo'yicha keyingi 1-yanvargacha qolgan kunlar (31-dekabrda — 1). */
export function daysUntilNewYear(now: Date): number {
  const { year, month, day } = tashkentDateParts(now);
  return Math.round((Date.UTC(year + 1, 0, 1) - Date.UTC(year, month - 1, day)) / DAY_MS);
}

/** 1–10 yanvar — tabrik, qolgan kunlarda — sanoq. */
export function isNewYearGreeting(now: Date): boolean {
  const { month, day } = tashkentDateParts(now);
  return month === 1 && day <= 10;
}

export type CountdownLabels = {
  greeting: string;
  greetingShort: string;
  days: (n: number) => string;
  daysShort: (n: number) => string;
};

/** O'zbekcha standart matnlar; komponentlar i18n tarjimalarini beradi. */
export const UZ_COUNTDOWN_LABELS: CountdownLabels = {
  greeting: "Yangi yil muborak!",
  greetingShort: "Muborak!",
  days: (n) => `Yangi yilga ${n} kun qoldi`,
  daysShort: (n) => `${n} kun qoldi`,
};

export function countdownText(
  now: Date,
  short: boolean,
  labels: CountdownLabels = UZ_COUNTDOWN_LABELS,
): string {
  if (isNewYearGreeting(now)) return short ? labels.greetingShort : labels.greeting;
  const n = daysUntilNewYear(now);
  return short ? labels.daysShort(n) : labels.days(n);
}

/** Progressdagi chana: 0–100 ga cheklanadi; 8% dan kam bo'lsa chana boshida turadi. */
export const SLED_MIN_PERCENT = 8;

export function sledLeft(percent: number): number {
  if (!Number.isFinite(percent)) return SLED_MIN_PERCENT;
  const clamped = Math.min(100, Math.max(0, percent));
  return clamped < SLED_MIN_PERCENT ? SLED_MIN_PERCENT : clamped;
}

/** Zarralar soni: to'liq — hammasi, yengil — yarmi, o'chiq — yo'q. */
export function particleCount(base: number, motion: SeasonalMotion): number {
  if (motion === "off" || base <= 0) return 0;
  return motion === "light" ? Math.ceil(base / 2) : base;
}

/** Banner varianti — kengligi bo'yicha (rahbar, admin, kompyuterdagi talaba — desk). */
export const DESK_MIN_WIDTH = 720;

export function bannerVariant(width: number): "desk" | "phone" {
  return width >= DESK_MIN_WIDTH ? "desk" : "phone";
}
