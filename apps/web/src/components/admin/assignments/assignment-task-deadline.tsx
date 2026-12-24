import { Loader2, Lock, LockOpen, RotateCcw } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { formatTashkentDate, todayStr } from "@/components/attendance/attendance-date-utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { dateLocale } from "@/i18n";
import { useSetTaskDeadlineExtension } from "@/lib/api/tasks";
import type { PracticeAssignment, Task } from "@/lib/api/types";

/**
 * Amaliyot tafsiloti → Topshiriqlar: deadline qulfi (2026-12-23). Deadline o'tgach talaba
 * topshiriq yuklay olmaydi; hamma adminlar holatni ko'radi, faqat Super Admin shu talabaga
 * muddati o'tgan topshiriqlarni tanlangan sanagacha qayta ochadi yoki ochishni bekor qiladi.
 */
export function AssignmentTaskDeadline({
  assignment,
  tasks,
  canEdit,
}: {
  assignment: PracticeAssignment;
  tasks: Task[];
  canEdit: boolean;
}) {
  const { t } = useTranslation();
  const setExtension = useSetTaskDeadlineExtension(assignment.id);
  const extension = assignment.task_deadline_extension ?? null;
  const today = todayStr();
  const [value, setValue] = useState(extension ?? "");

  useEffect(() => {
    setValue(extension ?? "");
  }, [extension]);

  const withDeadline = tasks.filter((x) => !!x.due_date);
  const locked = tasks.filter((x) => x.submission_locked && x.status !== "approved").length;
  // Deadline'i yo'q biriktirishda qulf ham, ochish ham kerak emas
  if (withDeadline.length === 0 && !extension) return null;

  const fmt = (d: string) => formatTashkentDate(d, dateLocale());
  const extensionActive = !!extension && extension >= today;
  const editable = canEdit && assignment.status !== "cancelled";
  const busy = setExtension.isPending;

  const submit = async (next: string | null) => {
    try {
      await setExtension.mutateAsync(next);
      toast.success(
        next ? t("taskDeadlineLock.saved", { date: fmt(next) }) : t("taskDeadlineLock.cleared"),
      );
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("common.error"));
    }
  };

  return (
    <div className="space-y-2 rounded-md border p-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        {locked > 0 ? (
          <Lock className="h-4 w-4 text-destructive" />
        ) : (
          <LockOpen className="h-4 w-4 text-muted-foreground" />
        )}
        <span className="font-medium">{t("taskDeadlineLock.title")}</span>
        {locked > 0 ? (
          <Badge variant="destructive">{t("taskDeadlineLock.lockedN", { n: locked })}</Badge>
        ) : (
          <Badge variant="outline">{t("taskDeadlineLock.noneLocked")}</Badge>
        )}
        {extensionActive && (
          <Badge variant="outline" className="border-amber-500 text-amber-700 dark:text-amber-400">
            {t("taskDeadlineLock.openUntil", { date: fmt(extension) })}
          </Badge>
        )}
      </div>
      <p className="text-xs text-muted-foreground">{t("taskDeadlineLock.hint")}</p>
      {extension && !extensionActive && (
        <p className="text-xs text-muted-foreground">
          {t("taskDeadlineLock.expired", { date: fmt(extension) })}
        </p>
      )}
      {editable && (
        <div className="flex flex-wrap items-end gap-2">
          <div className="space-y-1">
            <Label htmlFor={`td-${assignment.id}`} className="text-xs">
              {t("taskDeadlineLock.untilLabel")}
            </Label>
            <Input
              id={`td-${assignment.id}`}
              type="date"
              value={value}
              min={today}
              onChange={(e) => setValue(e.target.value)}
              className="h-8 w-44"
            />
          </div>
          <Button
            size="sm"
            onClick={() => void submit(value)}
            disabled={busy || !value || value < today || value === extension}
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <LockOpen className="h-4 w-4" />}
            {t("taskDeadlineLock.open")}
          </Button>
          {extension && (
            <Button size="sm" variant="outline" onClick={() => void submit(null)} disabled={busy}>
              <RotateCcw className="h-4 w-4" />
              {t("taskDeadlineLock.clear")}
            </Button>
          )}
        </div>
      )}
    </div>
  );
}
