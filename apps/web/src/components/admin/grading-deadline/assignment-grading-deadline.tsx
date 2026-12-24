import { CalendarClock, Loader2, RotateCcw, Save } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { formatTashkentDate, todayStr } from "@/components/attendance/attendance-date-utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { dateLocale } from "@/i18n";
import { useSetGradingDeadline } from "@/lib/api/grading";
import type { PracticeAssignment } from "@/lib/api/types";
import { supervisorLock } from "@/lib/grading-lock";

/**
 * Amaliyot tafsiloti → Baholash: amaliyot rahbari baholash muddati (2026-12-23).
 * Hamma adminlar muddatni ko'radi; Super Admin shu talaba uchun uzaytiradi yoki
 * sozlamadagi muddatga qaytaradi. Sozlama o'chiq bo'lsa muddat yo'q.
 */
export function AssignmentGradingDeadline({
  assignment,
  canEdit,
}: {
  assignment: PracticeAssignment;
  canEdit: boolean;
}) {
  const { t } = useTranslation();
  const setDeadline = useSetGradingDeadline(assignment.id);
  const deadline = assignment.grading_deadline ?? null;
  const override = assignment.grading_deadline_override ?? null;
  const fallback = assignment.grading_deadline_default ?? null;
  const [value, setValue] = useState(override ?? deadline ?? "");

  useEffect(() => {
    setValue(override ?? deadline ?? "");
  }, [override, deadline]);

  if (!deadline) {
    return canEdit ? (
      <p className="text-xs text-muted-foreground">{t("gradingLock.disabled")}</p>
    ) : null;
  }

  const lock = supervisorLock(assignment, todayStr());
  const passed = Boolean(assignment.grading_deadline_passed) || (lock.daysLeft ?? 0) < 0;
  const fmt = (d: string) => formatTashkentDate(d, dateLocale());
  const editable = canEdit && assignment.status !== "cancelled";
  const busy = setDeadline.isPending;

  const submit = async (next: string | null) => {
    try {
      await setDeadline.mutateAsync(next);
      toast.success(t("gradingLock.extendSaved"));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("common.error"));
    }
  };

  return (
    <div className="mb-3 space-y-2 rounded-md border p-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <CalendarClock className="h-4 w-4 text-muted-foreground" />
        <span className="font-medium">{t("gradingLock.extendTitle")}:</span>
        <span>{fmt(deadline)}</span>
        {passed ? (
          <Badge variant="destructive">{t("gradingLock.badgeClosed")}</Badge>
        ) : lock.soon ? (
          <Badge variant="outline" className="border-amber-500 text-amber-700">
            {t("gradingLock.badgeSoon", { date: fmt(deadline) })}
          </Badge>
        ) : null}
      </div>
      <div className="space-y-0.5 text-xs text-muted-foreground">
        {fallback && <div>{t("gradingLock.extendDefault", { date: fmt(fallback) })}</div>}
        {override && <div>{t("gradingLock.extendOverride", { date: fmt(override) })}</div>}
      </div>
      {editable && (
        <div className="flex flex-wrap items-end gap-2">
          <div className="space-y-1">
            <Label htmlFor={`gd-${assignment.id}`} className="text-xs">
              {t("gradingLock.extendLabel")}
            </Label>
            <Input
              id={`gd-${assignment.id}`}
              type="date"
              value={value}
              onChange={(e) => setValue(e.target.value)}
              className="h-8 w-44"
            />
          </div>
          <Button
            size="sm"
            onClick={() => void submit(value)}
            disabled={busy || !value || value === (override ?? deadline)}
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
            {t("gradingLock.extendSave")}
          </Button>
          {override && (
            <Button size="sm" variant="outline" onClick={() => void submit(null)} disabled={busy}>
              <RotateCcw className="h-4 w-4" />
              {t("gradingLock.extendReset")}
            </Button>
          )}
        </div>
      )}
    </div>
  );
}
