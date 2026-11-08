import { CalendarClock, Loader2, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import {
  formatPracticeMinutes,
  MAX_PRACTICE_MINUTES,
  parsePracticeMinutes,
} from "@/components/attendance/practice-duration";
import { describeRequestError } from "@/components/attendance/request-error";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  useDeleteStudentDailyHours,
  useSetStudentDailyHours,
  useStudentDailyHours,
} from "@/lib/api/students";
import type { Student } from "@/lib/api/types";

type Props = { student: Student };

/**
 * Talaba kartasida: ma'lum sanalar uchun individual soat majburiyati (TZ item 5).
 * Belgilangan sanada umumiy/individual sozlama o'rniga shu qiymat ishlatiladi;
 * boshqa kunlar o'zgarmaydi.
 */
export function DailyHoursSection({ student }: Props) {
  const { t } = useTranslation();
  const { data: rows, isPending } = useStudentDailyHours(student.id);
  const setHours = useSetStudentDailyHours();
  const del = useDeleteStudentDailyHours();

  const [date, setDate] = useState("");
  const [h, setH] = useState("");
  const [m, setM] = useState("0");
  const parsed = parsePracticeMinutes(h, m);

  const add = async () => {
    if (!date || parsed === null) return;
    try {
      await setHours.mutateAsync({ id: student.id, date, required_minutes: parsed });
      toast.success(t("dailyHours.toastSaved"));
      setDate("");
      setH("");
      setM("0");
    } catch (e) {
      toast.error(describeRequestError(e, t));
    }
  };

  const remove = async (d: string) => {
    try {
      await del.mutateAsync({ id: student.id, date: d });
      toast.success(t("dailyHours.toastRemoved"));
    } catch (e) {
      toast.error(describeRequestError(e, t));
    }
  };

  return (
    <div className="min-w-0 space-y-2">
      <h3 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
        <CalendarClock className="h-3.5 w-3.5" />
        {t("dailyHours.title")}
      </h3>
      <div className="space-y-3 rounded-md border border-border bg-muted/30 p-3">
        <p className="text-xs text-muted-foreground">{t("dailyHours.hint")}</p>

        {isPending && <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />}

        {rows && rows.length > 0 && (
          <ul className="space-y-1">
            {rows.map((r) => (
              <li
                key={r.id}
                className="flex items-center justify-between gap-2 rounded border border-border bg-background px-2 py-1 text-sm"
              >
                <span className="font-medium">{r.date}</span>
                <span className="ml-auto text-muted-foreground">
                  {formatPracticeMinutes(r.required_minutes, t)}
                </span>
                <Button
                  size="sm"
                  variant="ghost"
                  className="h-7 text-destructive"
                  onClick={() => void remove(r.date)}
                  disabled={del.isPending}
                  aria-label={t("common.delete")}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </Button>
              </li>
            ))}
          </ul>
        )}
        {rows && rows.length === 0 && (
          <p className="text-xs text-muted-foreground">{t("dailyHours.empty")}</p>
        )}

        <div className="flex flex-wrap items-end gap-2 border-t border-border/60 pt-3">
          <div>
            <Label htmlFor="dh-date" className="text-xs">
              {t("dailyHours.dateLabel")}
            </Label>
            <Input
              id="dh-date"
              type="date"
              value={date}
              onChange={(e) => setDate(e.target.value)}
              className="w-[160px]"
            />
          </div>
          <div className="w-20">
            <Label htmlFor="dh-h" className="text-xs">
              {t("practiceHours.hoursLabel")}
            </Label>
            <Input
              id="dh-h"
              type="number"
              inputMode="numeric"
              min={0}
              max={MAX_PRACTICE_MINUTES / 60}
              value={h}
              onChange={(e) => setH(e.target.value)}
              aria-invalid={parsed === null}
            />
          </div>
          <div className="w-20">
            <Label htmlFor="dh-m" className="text-xs">
              {t("practiceHours.minutesLabel")}
            </Label>
            <Input
              id="dh-m"
              type="number"
              inputMode="numeric"
              min={0}
              max={59}
              step={5}
              value={m}
              onChange={(e) => setM(e.target.value)}
              aria-invalid={parsed === null}
            />
          </div>
          <Button
            size="sm"
            onClick={() => void add()}
            disabled={!date || parsed === null || setHours.isPending}
          >
            {setHours.isPending ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Plus className="h-4 w-4" />
            )}
            {t("dailyHours.add")}
          </Button>
        </div>
      </div>
    </div>
  );
}
