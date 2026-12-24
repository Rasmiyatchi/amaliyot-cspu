import { CheckCircle2, Loader2, Save, Snowflake, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { formatTashkentDate } from "@/components/attendance/attendance-date-utils";
import { useTashkentToday } from "@/components/attendance/use-tashkent-today";
import { SeasonalBanner } from "@/components/seasonal/SeasonalBanner";
import { usePrefersReducedMotion } from "@/components/seasonal/useSeasonalDecor";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { dateLocale } from "@/i18n";
import { useUpdateSystemSettings } from "@/lib/api/system-settings";
import type { ISODate, SystemSettings } from "@/lib/api/types";
import {
  SEASONAL_ROLES,
  SEASONAL_THEMES,
  type SeasonalMotion,
  type SeasonalRole,
  type SeasonalScope,
  type SeasonalTheme,
} from "@/lib/seasonal-decor";
import { cn } from "@/lib/utils";

type Form = {
  enabled: boolean;
  theme: SeasonalTheme;
  start: ISODate;
  end: ISODate;
  scope: SeasonalScope;
  motion: SeasonalMotion;
  roles: SeasonalRole[];
  studentExtended: boolean;
  userOptOut: boolean;
};

function fromSettings(s: SystemSettings): Form {
  return {
    enabled: s.seasonal_decor_enabled ?? false,
    theme: s.seasonal_decor_theme ?? "newyear",
    start: s.seasonal_decor_start ?? "",
    end: s.seasonal_decor_end ?? "",
    scope: s.seasonal_decor_scope ?? "page",
    motion: s.seasonal_decor_motion ?? "full",
    roles: s.seasonal_decor_roles ?? [...SEASONAL_ROLES],
    studentExtended: s.seasonal_decor_student_extended ?? true,
    userOptOut: s.seasonal_decor_user_opt_out ?? true,
  };
}

const SCOPES: SeasonalScope[] = ["banner", "page"];
const SWATCH_BULBS = ["#F87171", "#FBBF24", "#34D399", "#60A5FA", "#F472B6", "#F87171"];
const MOTIONS: SeasonalMotion[] = ["off", "light", "full"];

/**
 * Sozlamalar → Mavsumiy bezak (2026-12-24). O'z «Saqlash» tugmasi bor. Faqat ko'rinish:
 * bezak banner ichida va sahifa ustidagi shaffof qatlamda chiziladi. Faqat super admin saqlaydi.
 */
export function SeasonalDecorCard({
  settings,
  canEdit,
}: {
  settings: SystemSettings;
  canEdit: boolean;
}) {
  const { t } = useTranslation();
  const update = useUpdateSystemSettings();
  const today = useTashkentToday();
  const reducedMotion = usePrefersReducedMotion();
  const saved = useMemo(() => fromSettings(settings), [settings]);
  const [form, setForm] = useState<Form>(saved);

  useEffect(() => {
    setForm(saved);
  }, [saved]);

  const set = <K extends keyof Form>(key: K, value: Form[K]) =>
    setForm((f) => ({ ...f, [key]: value }));
  const toggleRole = (role: SeasonalRole) =>
    setForm((f) => ({
      ...f,
      roles: SEASONAL_ROLES.filter((r) =>
        r === role ? !f.roles.includes(r) : f.roles.includes(r),
      ),
    }));

  const rangeInvalid = !!form.start && !!form.end && form.end < form.start;
  const dirty = JSON.stringify(form) !== JSON.stringify(saved);
  const disabled = !canEdit || update.isPending;

  // Holat — saqlangan sozlama bo'yicha (Toshkent sanasi)
  const status = !saved.enabled
    ? "off"
    : saved.start && today < saved.start
      ? "scheduled"
      : saved.end && today > saved.end
        ? "expired"
        : "active";

  const save = async () => {
    if (rangeInvalid || !canEdit) return;
    try {
      await update.mutateAsync({
        seasonal_decor_enabled: form.enabled,
        seasonal_decor_theme: form.theme,
        seasonal_decor_start: form.start || null,
        seasonal_decor_end: form.end || null,
        seasonal_decor_scope: form.scope,
        seasonal_decor_motion: form.motion,
        seasonal_decor_roles: form.roles,
        seasonal_decor_student_extended: form.studentExtended,
        seasonal_decor_user_opt_out: form.userOptOut,
      });
      toast.success(t("seasonal.admin.saved"));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("common.error"));
    }
  };

  const previewDecor = useMemo(
    () => ({
      theme: form.theme,
      scope: form.scope,
      motion: reducedMotion ? ("off" as const) : form.motion,
      extended: false,
    }),
    [form.theme, form.scope, form.motion, reducedMotion],
  );

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2 text-base">
          <Snowflake className="h-4 w-4" />
          {t("seasonal.admin.title")}
          <Badge
            variant="outline"
            className={cn(
              "ml-auto font-medium",
              status === "active" &&
                "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400",
              status === "scheduled" &&
                "border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-400",
            )}
          >
            {status === "scheduled"
              ? t("seasonal.admin.status.scheduled", {
                  date: formatTashkentDate(saved.start, dateLocale()),
                })
              : t(`seasonal.admin.status.${status}`)}
          </Badge>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-5">
        <CheckRow
          checked={form.enabled}
          onChange={(v) => set("enabled", v)}
          disabled={disabled}
          label={t("seasonal.admin.enable")}
          hint={t("seasonal.admin.enableHint")}
        />

        <fieldset className="space-y-2" disabled={disabled}>
          <legend className="text-sm font-medium">{t("seasonal.admin.effect")}</legend>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
            {SEASONAL_THEMES.map((theme) => (
              <button
                key={theme}
                type="button"
                aria-pressed={form.theme === theme}
                onClick={() => set("theme", theme)}
                className={cn(
                  "rounded-lg border p-2 text-left transition-colors disabled:cursor-not-allowed disabled:opacity-60",
                  form.theme === theme
                    ? "border-primary ring-2 ring-primary/30"
                    : "border-border hover:bg-muted/50",
                )}
              >
                <ThemeSwatch theme={theme} />
                <div className="mt-1.5 text-xs font-semibold">
                  {t(`seasonal.themes.${theme}.name`)}
                </div>
                <div className="text-[11px] leading-snug text-muted-foreground">
                  {t(`seasonal.themes.${theme}.hint`)}
                </div>
              </button>
            ))}
          </div>
        </fieldset>

        <div className="grid gap-4 sm:grid-cols-2">
          <DateField
            id="sd-start"
            label={t("seasonal.admin.start")}
            value={form.start}
            onChange={(v) => set("start", v)}
            disabled={disabled}
            clearLabel={t("seasonal.admin.clearDate")}
          />
          <DateField
            id="sd-end"
            label={t("seasonal.admin.end")}
            value={form.end}
            min={form.start || undefined}
            onChange={(v) => set("end", v)}
            disabled={disabled}
            invalid={rangeInvalid}
            clearLabel={t("seasonal.admin.clearDate")}
          />
          <p className="text-xs text-muted-foreground sm:col-span-2">
            {rangeInvalid ? (
              <span className="text-destructive">{t("seasonal.admin.rangeInvalid")}</span>
            ) : (
              t("seasonal.admin.datesHint")
            )}
          </p>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <Segmented
            label={t("seasonal.admin.scope")}
            value={form.scope}
            options={SCOPES.map((v) => ({ value: v, label: t(`seasonal.admin.scopes.${v}`) }))}
            onChange={(v) => set("scope", v)}
            disabled={disabled}
          />
          <Segmented
            label={t("seasonal.admin.motion")}
            value={form.motion}
            options={MOTIONS.map((v) => ({ value: v, label: t(`seasonal.admin.motions.${v}`) }))}
            onChange={(v) => set("motion", v)}
            disabled={disabled}
          />
        </div>

        <fieldset className="space-y-2" disabled={disabled}>
          <legend className="text-sm font-medium">{t("seasonal.admin.roles")}</legend>
          <div className="flex flex-wrap gap-x-5 gap-y-2">
            {SEASONAL_ROLES.map((role) => (
              <label key={role} className="flex cursor-pointer items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  className="h-4 w-4 accent-primary"
                  checked={form.roles.includes(role)}
                  onChange={() => toggleRole(role)}
                />
                {t(`seasonal.admin.roleNames.${role}`)}
              </label>
            ))}
          </div>
        </fieldset>

        <CheckRow
          checked={form.studentExtended}
          onChange={(v) => set("studentExtended", v)}
          disabled={disabled}
          label={t("seasonal.admin.studentExtended")}
          hint={form.scope === "banner" ? t("seasonal.admin.studentExtendedNeedsPage") : undefined}
        />
        <CheckRow
          checked={form.userOptOut}
          onChange={(v) => set("userOptOut", v)}
          disabled={disabled}
          label={t("seasonal.admin.userOptOut")}
        />

        <div className="space-y-1.5">
          <div className="text-sm font-medium">{t("seasonal.admin.preview")}</div>
          <section className="dash-welcome sd-host" aria-label={t("seasonal.admin.preview")}>
            <SeasonalBanner decor={previewDecor} />
            <div className="min-w-0">
              <span>{t("adminIndex.kickerSuper")}</span>
              <h2>{t("adminIndex.superAdminTitle")}</h2>
              <p>{t(`seasonal.themes.${form.theme}.name`)}</p>
            </div>
            <div className="progress-score shrink-0">
              <strong>1284</strong>
              <span>{t("adminIndex.totalStudentsCounter")}</span>
            </div>
          </section>
        </div>

        <div className="flex items-start gap-2 rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-800 dark:text-emerald-300">
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{t("seasonal.admin.safeNote")}</span>
        </div>

        <div className="flex justify-end">
          <Button
            size="sm"
            onClick={() => void save()}
            disabled={!canEdit || !dirty || rangeInvalid || update.isPending}
          >
            {update.isPending ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Save className="h-4 w-4" />
            )}
            {t("common.save")}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

function CheckRow({
  checked,
  onChange,
  disabled,
  label,
  hint,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  disabled: boolean;
  label: string;
  hint?: string;
}) {
  return (
    <label
      className={cn("flex items-start gap-3", disabled ? "cursor-not-allowed" : "cursor-pointer")}
    >
      <input
        type="checkbox"
        className="mt-0.5 h-4 w-4 accent-primary"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
      />
      <div>
        <div className="text-sm font-medium">{label}</div>
        {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
      </div>
    </label>
  );
}

function DateField({
  id,
  label,
  value,
  min,
  onChange,
  disabled,
  invalid,
  clearLabel,
}: {
  id: string;
  label: string;
  value: string;
  min?: string;
  onChange: (v: string) => void;
  disabled: boolean;
  invalid?: boolean;
  clearLabel: string;
}) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      <div className="flex items-center gap-2">
        <Input
          id={id}
          type="date"
          value={value}
          min={min}
          onChange={(e) => onChange(e.target.value)}
          disabled={disabled}
          aria-invalid={invalid || undefined}
          className="w-44"
        />
        {value && (
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="h-8 w-8"
            onClick={() => onChange("")}
            disabled={disabled}
            aria-label={clearLabel}
            title={clearLabel}
          >
            <X className="h-4 w-4" />
          </Button>
        )}
      </div>
    </div>
  );
}

function Segmented<T extends string>({
  label,
  value,
  options,
  onChange,
  disabled,
}: {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (v: T) => void;
  disabled: boolean;
}) {
  return (
    <div className="space-y-1.5">
      <div className="text-sm font-medium">{label}</div>
      <div
        className="inline-flex flex-wrap rounded-lg border border-border p-0.5"
        role="group"
        aria-label={label}
      >
        {options.map((o) => (
          <button
            key={o.value}
            type="button"
            aria-pressed={value === o.value}
            disabled={disabled}
            onClick={() => onChange(o.value)}
            className={cn(
              "rounded-md px-3 py-1.5 text-sm transition-colors disabled:cursor-not-allowed disabled:opacity-60",
              value === o.value
                ? "bg-primary text-primary-foreground"
                : "text-muted-foreground hover:bg-muted",
            )}
          >
            {o.label}
          </button>
        ))}
      </div>
    </div>
  );
}

/** Effekt kartochkasidagi kichik statik ko'rinish (animatsiyasiz). */
function ThemeSwatch({ theme }: { theme: SeasonalTheme }) {
  return (
    <div
      aria-hidden="true"
      className="relative h-11 overflow-hidden rounded-md"
      style={{ background: "linear-gradient(135deg, #1e1b4b 0%, #312e81 100%)" }}
    >
      <svg
        viewBox="0 0 120 44"
        preserveAspectRatio="xMidYMid slice"
        className="absolute inset-0 h-full w-full"
      >
        {theme === "night" && (
          <>
            <ellipse cx="40" cy="2" rx="40" ry="14" fill="rgba(45,212,191,.35)" />
            <path d="M98 8a8 8 0 1 0 3 13A6.5 6.5 0 0 1 98 8Z" fill="#FDE68A" />
            {[
              [14, 18],
              [30, 30],
              [52, 14],
              [70, 26],
              [84, 10],
            ].map(([x, y]) => (
              <circle key={`${x}`} cx={x} cy={y} r="1.1" fill="#fff" />
            ))}
          </>
        )}
        {theme === "newyear" && (
          <>
            <path
              d="M0 2 Q20 14 40 2 Q60 14 80 2 Q100 14 120 2"
              fill="none"
              stroke="#065F46"
              strokeWidth="1"
            />
            {SWATCH_BULBS.map((c, i) => (
              <circle key={i} cx={10 + i * 20} cy={i % 2 === 0 ? 6 : 9} r="2" fill={c} />
            ))}
            <path d="M92 40 L100 24 L108 40 Z" fill="#047857" />
            <path d="M0 44 L0 38 Q30 34 60 38 T120 37 L120 44 Z" fill="#E0E7FF" opacity=".9" />
          </>
        )}
        {theme === "rain" && (
          <>
            <rect width="120" height="44" fill="rgba(15,23,42,.35)" />
            <ellipse cx="40" cy="4" rx="34" ry="10" fill="#334155" />
            <ellipse cx="88" cy="2" rx="30" ry="9" fill="#475569" />
            {[12, 28, 44, 60, 76, 92, 108].map((x) => (
              <line
                key={x}
                x1={x}
                y1="16"
                x2={x - 4}
                y2="30"
                stroke="rgba(191,219,254,.8)"
                strokeWidth="1"
              />
            ))}
          </>
        )}
        {theme === "cloudy" && (
          <>
            <circle cx="70" cy="0" r="22" fill="rgba(254,240,138,.35)" />
            <circle cx="70" cy="0" r="10" fill="rgba(254,240,138,.8)" />
            <ellipse cx="34" cy="26" rx="22" ry="7" fill="rgba(255,255,255,.3)" />
            <ellipse cx="96" cy="32" rx="18" ry="6" fill="rgba(255,255,255,.25)" />
          </>
        )}
        {theme === "frost" && (
          <>
            <path d="M0 44 L120 44 L120 26 Q60 20 0 26 Z" fill="rgba(244,114,182,.35)" />
            <g stroke="#E0F2FE" strokeWidth="1.2" strokeLinecap="round" opacity=".7">
              <path d="M100 4V24M91 9 109 19M91 19 109 9" />
            </g>
            {[
              [24, 16],
              [46, 30],
              [66, 12],
            ].map(([x, y]) => (
              <rect
                key={`${x}`}
                x={x}
                y={y}
                width="3"
                height="3"
                fill="#E0F2FE"
                transform={`rotate(45 ${x} ${y})`}
              />
            ))}
          </>
        )}
      </svg>
    </div>
  );
}
