import { HTTPError } from "ky";
import { Info, Loader2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import {
  SearchableSelect,
  type SearchableOption,
} from "@/components/admin/academic/searchable-select";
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
import { useAllGroups } from "@/lib/api/academic";
import { useBulkPracticeExempt } from "@/lib/api/students";
import type { UUID } from "@/lib/api/types";

type Props = {
  open: boolean;
  /** Tanlangan talabalar; berilmasa — guruh bo'yicha */
  studentIds?: UUID[];
  onClose: () => void;
  /** 2-OTM qo'yilganlardan tugamagan biriktirishi borlar — ko'rib chiqish oynasi uchun */
  onStale?: (studentIds: UUID[]) => void;
};

/** «… (2-otm)-24/3» — ro'yxatda birinchi ko'rsatiladi. */
const SECOND_OTM_RE = /2\s*-\s*otm/i;

/** 2-OTM belgisini ommaviy qo'yish yoki olib tashlash (guruh yoki tanlangan talabalar). */
export function PracticeExemptDialog({ open, studentIds, onClose, onStale }: Props) {
  const { t } = useTranslation();
  const bySelection = !!studentIds?.length;
  const groups = useAllGroups({}, { enabled: open && !bySelection });
  const mutation = useBulkPracticeExempt();
  const [groupId, setGroupId] = useState<string | null>(null);
  const [value, setValue] = useState(true);

  useEffect(() => {
    if (open) {
      setGroupId(null);
      setValue(true);
    }
  }, [open]);

  const groupOptions: SearchableOption[] = useMemo(
    () =>
      (groups.data ?? [])
        .map((g) => ({
          value: g.id,
          label: g.name,
          hint: t("common.courseN", { n: g.course }),
        }))
        .sort(
          (a, b) =>
            Number(SECOND_OTM_RE.test(b.label)) - Number(SECOND_OTM_RE.test(a.label)) ||
            a.label.localeCompare(b.label),
        ),
    [groups.data, t],
  );

  const canSubmit = bySelection || !!groupId;

  const submit = async () => {
    try {
      const res = await mutation.mutateAsync(
        bySelection
          ? { value, student_ids: studentIds }
          : { value, group_ids: groupId ? [groupId as UUID] : [] },
      );
      toast.success(
        value
          ? t("practiceExempt.markedToast", { n: res.updated })
          : t("practiceExempt.unmarkedToast", { n: res.updated }),
      );
      onClose();
      if (value && res.stale_students > 0) onStale?.(res.student_ids);
    } catch (e) {
      toast.error(e instanceof HTTPError ? e.message : t("common.error"));
    }
  };

  const busy = mutation.isPending;

  return (
    <Dialog open={open} onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>{t("practiceExempt.dialogTitle")}</DialogTitle>
          <DialogDescription>{t("practiceExempt.dialogDescription")}</DialogDescription>
        </DialogHeader>

        <div className="space-y-4">
          <div className="space-y-1.5">
            <Label>{t("practiceExempt.actionLabel")}</Label>
            <div className="flex flex-wrap gap-4 text-sm">
              <label className="flex cursor-pointer items-center gap-2">
                <input
                  type="radio"
                  name="practice-exempt-value"
                  className="h-4 w-4 cursor-pointer accent-primary"
                  checked={value}
                  onChange={() => setValue(true)}
                />
                {t("practiceExempt.mark")}
              </label>
              <label className="flex cursor-pointer items-center gap-2">
                <input
                  type="radio"
                  name="practice-exempt-value"
                  className="h-4 w-4 cursor-pointer accent-primary"
                  checked={!value}
                  onChange={() => setValue(false)}
                />
                {t("practiceExempt.unmark")}
              </label>
            </div>
          </div>

          {bySelection ? (
            <p className="text-sm">
              {t("practiceExempt.selectedStudents", { n: studentIds?.length ?? 0 })}
            </p>
          ) : (
            <div className="space-y-1.5">
              <Label htmlFor="practice-exempt-group">{t("common.group")} *</Label>
              <SearchableSelect
                id="practice-exempt-group"
                value={groupId}
                onChange={setGroupId}
                options={groupOptions}
                loading={groups.isLoading}
                placeholder={t("practiceExempt.groupPlaceholder")}
              />
            </div>
          )}

          <Alert variant="info">
            <Info className="h-4 w-4" />
            <AlertDescription className="text-xs">
              {t("practiceExempt.dialogNote")}
            </AlertDescription>
          </Alert>
        </div>

        <DialogFooter>
          <Button type="button" variant="ghost" onClick={onClose} disabled={busy}>
            {t("common.cancel")}
          </Button>
          <Button type="button" onClick={submit} disabled={busy || !canSubmit}>
            {busy && <Loader2 className="h-4 w-4 animate-spin" />}
            {t("common.save")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
