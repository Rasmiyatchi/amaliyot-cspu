import { CalendarClock, Lock, ShieldAlert } from "lucide-react";
import { useTranslation } from "react-i18next";

import { formatTashkentDate } from "@/components/attendance/attendance-date-utils";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { dateLocale } from "@/i18n";
import type { SupervisorLock } from "@/lib/grading-lock";

/**
 * Amaliyot rahbari uchun baholash qulfi izohi (2026-12-23): kirish cheklangan, muddat o'tgan,
 * muddat yaqin yoki shunchaki muddat sanasi. Muddat yo'q va qulf yo'q bo'lsa — hech narsa.
 */
export function GradingLockNotice({ lock, className }: { lock: SupervisorLock; className?: string }) {
  const { t } = useTranslation();
  const locale = dateLocale();
  const date = lock.deadline ? formatTashkentDate(lock.deadline, locale) : "";

  if (lock.reason === "restricted") {
    return (
      <Alert variant="destructive" className={className}>
        <ShieldAlert className="h-4 w-4" />
        <AlertDescription>{t("gradingLock.restricted")}</AlertDescription>
      </Alert>
    );
  }
  if (lock.reason === "deadline") {
    return (
      <Alert variant="destructive" className={className}>
        <Lock className="h-4 w-4" />
        <AlertDescription>{t("gradingLock.deadlinePassed", { date })}</AlertDescription>
      </Alert>
    );
  }
  if (!lock.deadline) return null;
  if (lock.soon) {
    return (
      <Alert className={className}>
        <CalendarClock className="h-4 w-4" />
        <AlertDescription>
          {lock.daysLeft === 0
            ? t("gradingLock.deadlineToday", { date })
            : t("gradingLock.deadlineSoon", { date, days: lock.daysLeft })}
        </AlertDescription>
      </Alert>
    );
  }
  return (
    <p className={className ?? "text-xs text-muted-foreground"}>
      <CalendarClock className="mr-1 inline h-3.5 w-3.5 align-[-2px]" aria-hidden="true" />
      {t("gradingLock.deadlineInfo", { date })}
    </p>
  );
}

/** Ro'yxat qatori uchun qisqa belgi: cheklangan / yopilgan / muddat yaqin. */
export function GradingLockBadge({ lock }: { lock: SupervisorLock }) {
  const { t } = useTranslation();
  if (lock.reason === "restricted") {
    return <Badge variant="destructive">{t("gradingLock.badgeRestricted")}</Badge>;
  }
  if (lock.reason === "deadline") {
    return (
      <Badge variant="secondary" className="gap-1">
        <Lock className="h-3 w-3" aria-hidden="true" />
        {t("gradingLock.badgeClosed")}
      </Badge>
    );
  }
  if (lock.soon && lock.deadline) {
    return (
      <Badge variant="warning">
        {t("gradingLock.badgeSoon", { date: formatTashkentDate(lock.deadline, dateLocale()) })}
      </Badge>
    );
  }
  return null;
}
