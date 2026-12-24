import { HTTPError } from "ky";
import { AlertTriangle, Loader2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { formatTashkentDate } from "@/components/attendance/attendance-date-utils";
import {
  PracticeExemptBadge,
  StudentStatusBadge,
} from "@/components/admin/students/students-status-badge";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { dateLocale } from "@/i18n";
import { useCancelStaleAssignments, useStaleAssignments } from "@/lib/api/students";
import type { UUID } from "@/lib/api/types";

type Props = {
  open: boolean;
  /** Faqat shu talabalar (masalan, tahrirlangan talaba); berilmasa — barchasi */
  studentIds?: UUID[];
  onClose: () => void;
};

const MIN_REASON = 3;

/**
 * O'qimayotgan yoki 2-OTM talabalarning tugamagan biriktirishlari. Avtomatik bekor qilinmaydi:
 * admin kerakli talabalarni tanlab, sabab bilan bekor qiladi. Yakunlangan biriktirish va baholar
 * tegilmaydi; shartnoma ham o'z holicha qoladi.
 */
export function StaleAssignmentsDialog({ open, studentIds, onClose }: Props) {
  const { t } = useTranslation();
  const stale = useStaleAssignments(studentIds, { enabled: open });
  const cancel = useCancelStaleAssignments();
  const rows = useMemo(() => stale.data ?? [], [stale.data]);
  const [excluded, setExcluded] = useState<Set<string>>(() => new Set());
  const [reason, setReason] = useState("");

  useEffect(() => {
    if (open) {
      setExcluded(new Set());
      setReason("");
    }
  }, [open]);

  const chosen = rows.filter((r) => !excluded.has(r.student_id));
  const assignmentsCount = chosen.reduce((n, r) => n + r.assignments.length, 0);
  const allChecked = rows.length > 0 && chosen.length === rows.length;

  const toggle = (id: string) =>
    setExcluded((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const submit = async () => {
    const trimmed = reason.trim();
    if (trimmed.length < MIN_REASON) {
      toast.error(t("uiPromptDialog.minLengthError", { n: MIN_REASON }));
      return;
    }
    try {
      const res = await cancel.mutateAsync({
        student_ids: chosen.map((r) => r.student_id),
        reason: trimmed,
      });
      toast.success(
        t("staleAssignments.cancelledToast", { n: res.cancelled, students: res.students }),
      );
      onClose();
    } catch (e) {
      toast.error(e instanceof HTTPError ? e.message : t("common.error"));
    }
  };

  const busy = cancel.isPending;

  return (
    <Dialog open={open} onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-h-[92vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{t("staleAssignments.title")}</DialogTitle>
          <DialogDescription>{t("staleAssignments.description")}</DialogDescription>
        </DialogHeader>

        {stale.isLoading ? (
          <div className="flex justify-center py-8">
            <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
          </div>
        ) : stale.isError ? (
          <Alert variant="destructive">
            <AlertTriangle className="h-4 w-4" />
            <AlertDescription>{t("common.error")}</AlertDescription>
          </Alert>
        ) : rows.length === 0 ? (
          <p className="py-6 text-center text-sm text-muted-foreground">
            {t("staleAssignments.empty")}
          </p>
        ) : (
          <div className="space-y-3">
            <label className="flex cursor-pointer items-center gap-2 text-sm">
              <input
                type="checkbox"
                className="h-4 w-4 cursor-pointer accent-primary"
                checked={allChecked}
                onChange={(e) =>
                  setExcluded(e.target.checked ? new Set() : new Set(rows.map((r) => r.student_id)))
                }
              />
              {t("staleAssignments.selectAll", { n: rows.length })}
            </label>
            <ul className="divide-y divide-border rounded-lg border border-border">
              {rows.map((r) => (
                <li key={r.student_id} className="flex gap-3 px-3 py-2">
                  <input
                    type="checkbox"
                    className="mt-1 h-4 w-4 shrink-0 cursor-pointer accent-primary"
                    checked={!excluded.has(r.student_id)}
                    onChange={() => toggle(r.student_id)}
                    aria-label={r.full_name}
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-medium">{r.full_name}</span>
                      <StudentStatusBadge status={r.status} />
                      {r.practice_exempt && <PracticeExemptBadge />}
                    </div>
                    <div className="text-xs text-muted-foreground">
                      ID: {r.hemis_id}
                      {r.group_name ? ` · ${r.group_name}` : ""}
                    </div>
                    <ul className="mt-1 space-y-0.5 text-xs">
                      {r.assignments.map((a) => (
                        <li key={a.id} className="text-muted-foreground">
                          <span className="text-foreground">{a.practice_type_name}</span>
                          {" · "}
                          {formatTashkentDate(a.start_date, dateLocale())} –{" "}
                          {formatTashkentDate(a.end_date, dateLocale())}
                          {" · "}
                          {t(`adminAssignments.tabs.${a.status}`)}
                        </li>
                      ))}
                    </ul>
                  </div>
                </li>
              ))}
            </ul>
            <div className="space-y-1.5">
              <Label htmlFor="stale-reason">{t("staleAssignments.reasonLabel")} *</Label>
              <Textarea
                id="stale-reason"
                rows={2}
                maxLength={500}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder={t("staleAssignments.reasonPlaceholder")}
              />
              <p className="text-xs text-muted-foreground">{t("staleAssignments.keepNote")}</p>
            </div>
          </div>
        )}

        <DialogFooter>
          <Button type="button" variant="ghost" onClick={onClose} disabled={busy}>
            {t("staleAssignments.later")}
          </Button>
          {rows.length > 0 && (
            <Button
              type="button"
              variant="destructive"
              onClick={submit}
              disabled={busy || chosen.length === 0}
            >
              {busy && <Loader2 className="h-4 w-4 animate-spin" />}
              {t("staleAssignments.cancelButton", { n: assignmentsCount })}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
