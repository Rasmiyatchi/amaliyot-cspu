import { CalendarClock, Loader2, Save } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useUpdateSystemSettings } from "@/lib/api/system-settings";
import type { SystemSettings } from "@/lib/api/types";

/** Backend `SystemSettingsUpdate.final_report_grace_days`: 0–365; standart — 7 hafta. */
const DEFAULT_GRACE_DAYS = 49;
const MAX_GRACE_DAYS = 365;

/**
 * Sozlamalar → Yakuniy hisobot topshirish muddati (2026-12-20). O'z «Saqlash» tugmasi bor.
 * Amaliyot tugagach yangi hisobot faqat N kun ichida yuklanadi; qaytarilgan hisobotni qayta
 * yuklash har doim mumkin. O'chirilsa — cheklov yo'q.
 */
export function FinalReportDeadlineCard({ settings }: { settings: SystemSettings }) {
  const { t } = useTranslation();
  const update = useUpdateSystemSettings();
  const savedEnabled = settings.final_report_deadline_enabled ?? true;
  const savedDays = settings.final_report_grace_days ?? DEFAULT_GRACE_DAYS;
  const [enabled, setEnabled] = useState(savedEnabled);
  const [days, setDays] = useState(String(savedDays));

  useEffect(() => {
    setEnabled(savedEnabled);
    setDays(String(savedDays));
  }, [savedEnabled, savedDays]);

  const n = Number(days);
  const valid = days.trim() !== "" && Number.isInteger(n) && n >= 0 && n <= MAX_GRACE_DAYS;
  const dirty = enabled !== savedEnabled || (valid && n !== savedDays);

  const save = async () => {
    if (!valid) return;
    try {
      await update.mutateAsync({
        final_report_deadline_enabled: enabled,
        final_report_grace_days: n,
      });
      toast.success(t("finalReportDeadline.saved"));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("common.error"));
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <CalendarClock className="h-4 w-4" />
          {t("finalReportDeadline.title")}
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
            <div className="text-sm font-medium">{t("finalReportDeadline.enableLabel")}</div>
            <p className="text-xs text-muted-foreground">{t("finalReportDeadline.enableHint")}</p>
          </div>
        </label>
        <div className="space-y-1.5">
          <Label htmlFor="frd-days">{t("finalReportDeadline.daysLabel")}</Label>
          <div className="flex items-center gap-2">
            <Input
              id="frd-days"
              type="number"
              min={0}
              max={MAX_GRACE_DAYS}
              value={days}
              onChange={(e) => setDays(e.target.value)}
              className="w-24"
              aria-invalid={!valid}
              disabled={!enabled}
            />
            <span className="text-sm text-muted-foreground">
              {valid
                ? t("finalReportDeadline.daysUnit", { weeks: Math.round((n / 7) * 10) / 10 })
                : null}
            </span>
          </div>
          {!valid && (
            <p className="text-xs text-destructive">
              {t("finalReportDeadline.daysInvalid", { max: MAX_GRACE_DAYS })}
            </p>
          )}
          <p className="text-xs text-muted-foreground">{t("finalReportDeadline.daysHint")}</p>
        </div>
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
