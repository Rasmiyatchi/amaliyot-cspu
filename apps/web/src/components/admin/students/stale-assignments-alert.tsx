import { ClipboardX } from "lucide-react";
import { useState } from "react";
import { Trans, useTranslation } from "react-i18next";

import { StaleAssignmentsDialog } from "@/components/admin/students/stale-assignments-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

type Props = {
  /** O'qimayotgan yoki 2-OTM, lekin tugamagan biriktirishi bor talabalar soni */
  count: number;
  /** Biriktirishlarni bekor qilish huquqi (practice) — bo'lmasa faqat ogohlantirish */
  canManage: boolean;
};

/**
 * Status o'zgarganda yoki 2-OTM qo'yilganda biriktirish avtomatik bekor qilinmaydi — shu karta
 * admin'ga eslatadi va ko'rib chiqish oynasini ochadi.
 */
export function StaleAssignmentsAlert({ count, canManage }: Props) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  if (count <= 0) return null;

  return (
    <div className="relative overflow-hidden rounded-xl border border-rose-500/30 bg-rose-500/5 p-4 shadow-sm sm:p-5">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div className="flex items-start gap-3.5 sm:items-center">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-rose-500/15 text-rose-600 dark:text-rose-400">
            <ClipboardX className="h-6 w-6" />
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-base font-bold text-foreground">
                {t("staleAssignments.alertTitle")}
              </h3>
              <Badge
                variant="outline"
                className="border-rose-500/30 bg-rose-500/10 text-xs font-bold text-rose-700 dark:text-rose-300"
              >
                {t("adminMonitoring.unassigned.count", { count })}
              </Badge>
            </div>
            <p className="mt-0.5 text-xs text-muted-foreground sm:text-sm">
              <Trans
                i18nKey="staleAssignments.alertBody"
                values={{ count }}
                components={[<b key="0" className="text-rose-600 dark:text-rose-400" />]}
              />
            </p>
          </div>
        </div>
        {canManage && (
          <Button
            size="sm"
            variant="outline"
            className="shrink-0 gap-1.5 border-rose-500/30 text-xs"
            onClick={() => setOpen(true)}
          >
            {t("staleAssignments.review")}
          </Button>
        )}
      </div>
      <StaleAssignmentsDialog open={open} onClose={() => setOpen(false)} />
    </div>
  );
}
