import { Loader2, Lock, Save, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { formatTashkentDate } from "@/components/attendance/attendance-date-utils";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { dateLocale } from "@/i18n";
import { useUpdateSystemSettings } from "@/lib/api/system-settings";
import type { SystemSettings } from "@/lib/api/types";

/** Backend `SystemSettingsUpdate.grading_deadline_days`: 0–365; standart — 14 kun. */
const DEFAULT_DAYS = 14;
const MAX_DAYS = 365;

/**
 * Sozlamalar → Amaliyot rahbari baholash muddati (2026-12-23). O'z «Saqlash» tugmasi bor.
 * Semestr uchun aniq sana qo'yilsa — o'sha sana, qo'yilmasa — amaliyot tugagach N kun.
 * Muddat o'tgach rahbar baholay olmaydi, qaydnoma yakuniy bo'ladi (baholanmagan — 0).
 */
export function GradingDeadlineCard({ settings }: { settings: SystemSettings }) {
  const { t } = useTranslation();
  const update = useUpdateSystemSettings();
  const savedEnabled = settings.grading_deadline_enabled ?? false;
  const savedDays = settings.grading_deadline_days ?? DEFAULT_DAYS;
  const savedFall = settings.grading_deadline_fall_date ?? "";
  const savedSpring = settings.grading_deadline_spring_date ?? "";
  const [enabled, setEnabled] = useState(savedEnabled);
  const [days, setDays] = useState(String(savedDays));
  const [fall, setFall] = useState(savedFall);
  const [spring, setSpring] = useState(savedSpring);

  useEffect(() => {
    setEnabled(savedEnabled);
    setDays(String(savedDays));
    setFall(savedFall);
    setSpring(savedSpring);
  }, [savedEnabled, savedDays, savedFall, savedSpring]);

  const n = Number(days);
  const valid = days.trim() !== "" && Number.isInteger(n) && n >= 0 && n <= MAX_DAYS;
  const dirty =
    enabled !== savedEnabled ||
    (valid && n !== savedDays) ||
    fall !== savedFall ||
    spring !== savedSpring;

  const save = async () => {
    if (!valid) return;
    try {
      await update.mutateAsync({
        grading_deadline_enabled: enabled,
        grading_deadline_days: n,
        grading_deadline_fall_date: fall || null,
        grading_deadline_spring_date: spring || null,
      });
      toast.success(t("supervisorGradingDeadline.saved"));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("common.error"));
    }
  };

  const dateField = (
    id: string,
    label: string,
    value: string,
    onChange: (v: string) => void,
  ) => (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      <div className="flex items-center gap-2">
        <Input
          id={id}
          type="date"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="w-44"
          disabled={!enabled}
        />
        {value && enabled && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => onChange("")}
            aria-label={t("supervisorGradingDeadline.clearDate")}
          >
            <X className="h-4 w-4" />
          </Button>
        )}
      </div>
    </div>
  );

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <Lock className="h-4 w-4" />
          {t("supervisorGradingDeadline.title")}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <label className="flex cursor-pointer items-start gap-3">
          <input
            type="checkbox"
            className="mt-0.5 h-4 w-4 accent-primary"
            checked={enabled}
            onChange={(e) => setEnabled(e.target.checked)}
          />
          <div>
            <div className="text-sm font-medium">{t("supervisorGradingDeadline.enableLabel")}</div>
            <p className="text-xs text-muted-foreground">
              {t("supervisorGradingDeadline.enableHint")}
            </p>
          </div>
        </label>

        <div className="grid gap-4 sm:grid-cols-2">
          {dateField("gd-fall", t("supervisorGradingDeadline.fallLabel"), fall, setFall)}
          {dateField("gd-spring", t("supervisorGradingDeadline.springLabel"), spring, setSpring)}
        </div>
        <p className="text-xs text-muted-foreground">{t("supervisorGradingDeadline.dateHint")}</p>

        <div className="space-y-1.5">
          <Label htmlFor="gd-days">{t("supervisorGradingDeadline.daysLabel")}</Label>
          <div className="flex items-center gap-2">
            <Input
              id="gd-days"
              type="number"
              min={0}
              max={MAX_DAYS}
              value={days}
              onChange={(e) => setDays(e.target.value)}
              className="w-24"
              aria-invalid={!valid}
              disabled={!enabled}
            />
            <span className="text-sm text-muted-foreground">
              {t("supervisorGradingDeadline.daysUnit")}
            </span>
          </div>
          {!valid && (
            <p className="text-xs text-destructive">
              {t("supervisorGradingDeadline.daysInvalid", { max: MAX_DAYS })}
            </p>
          )}
        </div>

        {savedEnabled && settings.grading_deadline_enabled_on && (
          <p className="text-xs text-muted-foreground">
            {t("supervisorGradingDeadline.enabledOn", {
              date: formatTashkentDate(settings.grading_deadline_enabled_on, dateLocale()),
            })}
          </p>
        )}

        <div className="flex justify-end">
          <Button
            size="sm"
            onClick={() => void save()}
            disabled={!dirty || !valid || update.isPending}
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
