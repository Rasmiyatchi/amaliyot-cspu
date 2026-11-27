import { FileSignature, FileText, Loader2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  downloadSupervisorQaydnoma,
  type SupervisorReportFilters,
} from "@/lib/api/supervisor-report";
import type { UUID } from "@/lib/api/types";

function useQaydnomaDownload() {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const run = async (filters: SupervisorReportFilters & { assignment_id?: UUID }) => {
    setBusy(true);
    try {
      await downloadSupervisorQaydnoma(filters);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("supervisorStudents.qaydnoma.failed"));
    } finally {
      setBusy(false);
    }
  };
  return { busy, run };
}

/**
 * "Talabalarim" → yuqori o'ng: "Qaydnoma shakllantirish" (2026-11-27). Kamida bitta talaba
 * baholangach ko'rinadi. PDF'da ekrandagi yil/semestr bo'yicha BARCHA talabalar (baholanmagan
 * — "—"), pastda bo'lim boshlig'i va amaliyot rahbari imzo joylari.
 */
export function QaydnomaCard({
  graded,
  total,
  filters,
}: {
  graded: number;
  total: number;
  filters: SupervisorReportFilters;
}) {
  const { t } = useTranslation();
  const { busy, run } = useQaydnomaDownload();
  if (graded === 0) return null;
  return (
    <div className="w-full rounded-lg border border-border bg-card p-3 sm:w-72">
      <div className="flex items-center gap-2 text-sm font-semibold">
        <FileSignature className="h-4 w-4 text-primary" aria-hidden="true" />
        {t("supervisorStudents.qaydnoma.title")}
      </div>
      <p className="mt-1 text-xs text-muted-foreground">
        {t("supervisorStudents.qaydnoma.graded", { graded, total })}
      </p>
      <p className="mt-1 text-[11px] leading-snug text-muted-foreground">
        {t("supervisorStudents.qaydnoma.hint")}
      </p>
      <Button
        size="sm"
        className="mt-2 w-full gap-1.5"
        disabled={busy}
        onClick={() => void run(filters)}
      >
        {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileText className="h-4 w-4" />}
        {t("supervisorStudents.qaydnoma.download")}
      </Button>
    </div>
  );
}

/** Baholash oynasi: shu talaba uchun qaydnoma (faqat baholangandan keyin ko'rsatiladi). */
export function QaydnomaSingleButton({ assignmentId }: { assignmentId: UUID }) {
  const { t } = useTranslation();
  const { busy, run } = useQaydnomaDownload();
  return (
    <Button
      size="sm"
      variant="outline"
      className="gap-1.5"
      disabled={busy}
      onClick={() => void run({ assignment_id: assignmentId })}
    >
      {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileSignature className="h-4 w-4" />}
      {t("supervisorStudents.qaydnoma.single")}
    </Button>
  );
}
