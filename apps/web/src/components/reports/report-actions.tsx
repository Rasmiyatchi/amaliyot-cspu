import { ChevronDown, Download, History, Loader2, Undo2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { describeRequestError } from "@/components/attendance/request-error";
import { formatTashkentDateTime } from "@/components/attendance/attendance-date-utils";
import { Button } from "@/components/ui/button";
import { PromptDialog } from "@/components/ui/prompt-dialog";
import { dateLocale } from "@/i18n";
import type { ReportPreviousFile } from "@/lib/api/final-reports";
import type { Attachment } from "@/lib/api/uploads";
import { downloadAttachment } from "@/lib/api/uploads";
import { RETURN_REASON_MAX, RETURN_REASON_MIN } from "@/components/reports/report-rules";

/** Sabab so'raydigan tasdiqlash oynasi bilan «Qayta ishlashga qaytarish» tugmasi. */
export function ReturnReportButton({
  onReturn,
  isPending,
}: {
  onReturn: (reason: string) => Promise<unknown>;
  isPending: boolean;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);

  const handleConfirm = async (reason: string) => {
    try {
      await onReturn(reason);
      toast.success(t("reportReturn.toast"));
      setOpen(false);
    } catch (e) {
      toast.error(describeRequestError(e, t));
    }
  };

  return (
    <>
      <Button
        size="sm"
        variant="outline"
        className="text-destructive hover:bg-destructive/10 hover:text-destructive"
        onClick={() => setOpen(true)}
        disabled={isPending}
      >
        <Undo2 className="h-4 w-4" />
        {t("reportReturn.button")}
      </Button>
      <PromptDialog
        open={open}
        title={t("reportReturn.title")}
        description={t("reportReturn.description")}
        label={t("reportReturn.reasonLabel")}
        placeholder={t("reportReturn.reasonPlaceholder")}
        confirmText={t("reportReturn.confirm")}
        minLength={RETURN_REASON_MIN}
        maxLength={RETURN_REASON_MAX}
        variant="destructive"
        isPending={isPending}
        onConfirm={(reason) => void handleConfirm(reason)}
        onClose={() => setOpen(false)}
      />
    </>
  );
}

function PreviousFileRow({ item }: { item: ReportPreviousFile }) {
  const { t } = useTranslation();
  const [downloading, setDownloading] = useState(false);
  const att: Attachment = item.file_attachment;

  const handleDownload = async () => {
    setDownloading(true);
    try {
      await downloadAttachment(att);
    } catch (e) {
      toast.error(describeRequestError(e, t, "common.downloadError"));
    } finally {
      setDownloading(false);
    }
  };

  return (
    <li className="flex items-start justify-between gap-2 rounded-md border border-border bg-muted/20 p-2">
      <div className="min-w-0 flex-1 text-xs">
        <div className="truncate font-medium">{att.name}</div>
        <div className="text-muted-foreground">
          {t("reportHistory.replacedAt", {
            date: formatTashkentDateTime(item.replaced_at, dateLocale()),
          })}
        </div>
        {item.reviewer_note && (
          <div className="mt-0.5 break-words text-muted-foreground">
            <span className="font-medium">{t("common.note")}:</span> {item.reviewer_note}
          </div>
        )}
      </div>
      <Button
        size="sm"
        variant="ghost"
        className="shrink-0"
        onClick={() => void handleDownload()}
        disabled={downloading}
        aria-label={t("common.download")}
        title={t("common.download")}
      >
        {downloading ? (
          <Loader2 className="h-4 w-4 animate-spin" />
        ) : (
          <Download className="h-4 w-4" />
        )}
      </Button>
    </li>
  );
}

/** «Oldingi variantlar (N)» — almashtirilgan eski fayllar (faqat ko'rish va yuklab olish). */
export function PreviousFilesList({ files }: { files: ReportPreviousFile[] | null | undefined }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  if (!files || files.length === 0) return null;
  // Eng yangisi birinchi
  const ordered = [...files].reverse();

  return (
    <div className="space-y-2">
      <button
        type="button"
        className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground hover:text-foreground"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
      >
        <History className="h-3.5 w-3.5" />
        {t("reportHistory.title", { n: files.length })}
        <ChevronDown className={`h-3.5 w-3.5 transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && (
        <ul className="space-y-1.5">
          {ordered.map((item, i) => (
            <PreviousFileRow key={`${item.replaced_at}-${i}`} item={item} />
          ))}
        </ul>
      )}
    </div>
  );
}
