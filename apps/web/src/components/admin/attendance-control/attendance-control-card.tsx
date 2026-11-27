import { Loader2, Save, ShieldAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useUpdateSystemSettings } from "@/lib/api/system-settings";
import type { SystemSettings } from "@/lib/api/types";

/**
 * Sozlamalar → Davomat nazorati (2026-11-26). O'z "Saqlash" tugmasi bor — sahifadagi umumiy
 * saqlashga ta'sir qilmaydi. Yoqilganda chegaradan past talabalar Super Admin'ga ogohlantirish
 * sifatida ko'rinadi; kirish FAQAT tasdiqdan keyin cheklanadi (avtomatik emas).
 */
export function AttendanceControlCard({ settings }: { settings: SystemSettings }) {
  const { t } = useTranslation();
  const update = useUpdateSystemSettings();
  const savedEnabled = settings.attendance_control_enabled ?? false;
  const savedThreshold = settings.attendance_threshold ?? 60;
  const [enabled, setEnabled] = useState(savedEnabled);
  const [threshold, setThreshold] = useState(String(savedThreshold));

  useEffect(() => {
    setEnabled(savedEnabled);
    setThreshold(String(savedThreshold));
  }, [savedEnabled, savedThreshold]);

  const n = Number(threshold);
  const valid = Number.isInteger(n) && n >= 1 && n <= 100;
  const dirty = enabled !== savedEnabled || (valid && n !== savedThreshold);

  const save = async () => {
    if (!valid) return;
    try {
      await update.mutateAsync({ attendance_control_enabled: enabled, attendance_threshold: n });
      toast.success(t("attendanceControl.settingsSaved"));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("common.error"));
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <ShieldAlert className="h-4 w-4" />
          {t("attendanceControl.settingsTitle")}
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
            <div className="text-sm font-medium">{t("attendanceControl.enableLabel")}</div>
            <p className="text-xs text-muted-foreground">
              {t("attendanceControl.enableHint", { n: valid ? n : savedThreshold })}
            </p>
          </div>
        </label>
        <div className="space-y-1.5">
          <Label htmlFor="ac-threshold">{t("attendanceControl.thresholdLabel")}</Label>
          <div className="flex items-center gap-2">
            <Input
              id="ac-threshold"
              type="number"
              min={1}
              max={100}
              value={threshold}
              onChange={(e) => setThreshold(e.target.value)}
              className="w-24"
              aria-invalid={!valid}
            />
            <span className="text-sm text-muted-foreground">%</span>
          </div>
          {!valid && (
            <p className="text-xs text-destructive">{t("attendanceControl.thresholdInvalid")}</p>
          )}
          <p className="text-xs text-muted-foreground">{t("attendanceControl.thresholdHint")}</p>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Button asChild variant="link" className="h-auto p-0 text-xs">
            <Link to="/admin/access-restrictions?view=warnings">
              {t("attendanceControl.openWarnings")}
            </Link>
          </Button>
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
            {t("attendanceControl.save")}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
