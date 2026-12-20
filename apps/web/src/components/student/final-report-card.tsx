import {
  CalendarClock,
  CheckCircle2,
  Clock,
  Download,
  FileText,
  Loader2,
  Trash2,
  Upload,
  XCircle,
} from "lucide-react";
import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { formatTashkentDate } from "@/components/attendance/attendance-date-utils";
import { describeRequestError } from "@/components/attendance/request-error";
import { UploadLimitHint, UploadProgressCard } from "@/components/upload-progress";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { uploadStandaloneFile } from "@/lib/api/documents";
import {
  useDeleteFinalReport,
  useFinalReportForAssignment,
  useFinalReportWindow,
  useSubmitFinalReport,
  type FinalReportStatus,
} from "@/lib/api/final-reports";
import { downloadAttachment } from "@/lib/api/uploads";
import type { Attachment } from "@/lib/api/uploads";
import type { UUID } from "@/lib/api/types";
import { isUploadCancelled, useFileUpload, useUploadLimit } from "@/lib/upload";
import { dateLocale } from "@/i18n";

const STATUS_LABEL: Record<FinalReportStatus, string> = {
  draft: "studentFinalReportCard.status.draft",
  submitted: "studentFinalReportCard.status.submitted",
  approved: "studentFinalReportCard.status.approved",
  rejected: "studentFinalReportCard.status.rejected",
};

function StatusBadge({ status }: { status: FinalReportStatus }) {
  const { t } = useTranslation();
  if (status === "approved")
    return (
      <Badge className="bg-success text-success-foreground">
        <CheckCircle2 className="mr-1 h-3 w-3" />
        {t(STATUS_LABEL[status])}
      </Badge>
    );
  if (status === "rejected")
    return (
      <Badge variant="destructive">
        <XCircle className="mr-1 h-3 w-3" />
        {t(STATUS_LABEL[status])}
      </Badge>
    );
  return (
    <Badge variant="secondary">
      <Clock className="mr-1 h-3 w-3" />
      {t(STATUS_LABEL[status])}
    </Badge>
  );
}

/** `title` — semestrli amaliyotda «Kuzgi semestr hisoboti» / «Yakuniy hisobot (bahorgi)». */
export function FinalReportCard({
  assignmentId,
  title: cardTitle,
}: {
  assignmentId: UUID;
  title?: string;
}) {
  const { t } = useTranslation();
  const { data: report, isPending } = useFinalReportForAssignment(assignmentId);
  const { data: win } = useFinalReportWindow(assignmentId);
  const submit = useSubmitFinalReport();
  const del = useDeleteFinalReport();
  const [title, setTitle] = useState(() => t("studentFinalReportCard.title"));
  const [attachment, setAttachment] = useState<Attachment | null>(null);
  const fileUpload = useFileUpload();
  const maxBytes = useUploadLimit();
  const uploading = fileUpload.isUploading;
  const [downloading, setDownloading] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const handleFile = async (file: File) => {
    try {
      const att = await fileUpload.run(file, (control) =>
        uploadStandaloneFile(file, { ...control, maxBytes }),
      );
      setAttachment(att);
      toast.success(t("studentFinalReportCard.toasts.fileUploaded"));
    } catch (e) {
      if (isUploadCancelled(e)) return;
      toast.error(describeRequestError(e, t, "studentFinalReportCard.errors.uploadError"));
    }
  };

  const handleSubmit = async () => {
    if (!attachment) {
      toast.error(t("studentFinalReportCard.errors.fileRequired"));
      return;
    }
    if (!title.trim()) {
      toast.error(t("studentFinalReportCard.errors.titleRequired"));
      return;
    }
    try {
      await submit.mutateAsync({
        assignmentId,
        data: { title: title.trim(), file_attachment: attachment },
      });
      toast.success(t("studentFinalReportCard.toasts.submitted"));
      setAttachment(null);
    } catch (e) {
      toast.error(describeRequestError(e, t));
    }
  };

  const handleDownload = async () => {
    if (!report || downloading) return;
    setDownloading(true);
    try {
      await downloadAttachment(report.file_attachment);
    } catch (e) {
      toast.error(describeRequestError(e, t, "common.downloadError"));
    } finally {
      setDownloading(false);
    }
  };

  const handleDelete = async () => {
    if (!report) return;
    try {
      await del.mutateAsync(report.id);
      toast.success(t("studentFinalReportCard.toasts.deleted"));
      setConfirmDelete(false);
    } catch (e) {
      toast.error(describeRequestError(e, t));
    }
  };

  const isApproved = report?.status === "approved";
  const canResubmit = !report || report.status === "rejected";
  // Muddat (2026-12-20): server javobi bo'lmasa (eski backend) — avvalgidek ruxsat
  const blocked = canResubmit && !!win && !win.can_submit;
  const canUpload = canResubmit && !blocked;
  const deadlineText = win?.deadline ? formatTashkentDate(win.deadline, dateLocale()) : null;
  const showDeadline = !!deadlineText && !isApproved && !blocked;
  const historyCount = report?.previous_files_count ?? 0;
  // Faqat "Kutilmoqda" (submitted) holatidagi hisobotni talaba o'chira oladi (TZ item 12).
  // Oldingi variantlari bor hisobot o'chirilmaydi — aks holda tarix yo'qoladi (TZ 2026-12-19)
  const canDelete = report?.status === "submitted" && historyCount === 0;
  const busy = submit.isPending || uploading;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <FileText className="h-4 w-4 text-primary" />
          {cardTitle ?? t("studentFinalReportCard.title")}
          {report && <StatusBadge status={report.status} />}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {isPending && (
          <div className="flex h-12 items-center justify-center">
            <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
          </div>
        )}

        {!isPending && report && (
          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2 rounded-md border border-border bg-muted/30 p-3">
              <div className="flex flex-1 items-center gap-2 min-w-0">
                <FileText className="h-4 w-4 shrink-0 text-muted-foreground" />
                <div className="min-w-0">
                  <div className="truncate text-sm font-medium">{report.title}</div>
                  <div className="truncate text-xs text-muted-foreground">
                    {report.file_attachment.name}
                  </div>
                </div>
              </div>
              <Button
                size="sm"
                variant="outline"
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
            </div>

            {report.status === "rejected" && report.reviewer_note && (
              <Alert variant="destructive">
                <AlertDescription>
                  <div className="font-medium">{t("studentFinalReportCard.rejectReason")}</div>
                  <div className="mt-1 text-sm">{report.reviewer_note}</div>
                </AlertDescription>
              </Alert>
            )}

            {report.status === "rejected" && (
              <p className="text-xs text-muted-foreground">
                {t("studentFinalReportCard.archiveLockedHint")}
              </p>
            )}

            {isApproved && (
              <Alert>
                <AlertDescription className="space-y-1 text-sm">
                  <div>{t("studentFinalReportCard.approvedInfo")}</div>
                  <div className="text-muted-foreground">
                    {t("studentFinalReportCard.changeViaSupervisor")}
                  </div>
                </AlertDescription>
              </Alert>
            )}

            {historyCount > 0 && (
              <p className="text-xs text-muted-foreground">
                {t("studentFinalReportCard.previousCount", { n: historyCount })}
              </p>
            )}

            {canDelete && (
              <div className="flex items-center justify-between gap-2 rounded-md border border-dashed border-border p-2">
                <span className="text-xs text-muted-foreground">
                  {t("studentFinalReportCard.deleteHint")}
                </span>
                <Button
                  size="sm"
                  variant="ghost"
                  className="shrink-0 text-destructive"
                  onClick={() => setConfirmDelete(true)}
                  disabled={del.isPending}
                >
                  <Trash2 className="h-4 w-4" />
                  {t("studentFinalReportCard.delete")}
                </Button>
              </div>
            )}
          </div>
        )}

        {!isPending && showDeadline && win && (
          <div className="flex flex-wrap items-center gap-x-1.5 gap-y-1 text-xs text-muted-foreground">
            <CalendarClock className="h-3.5 w-3.5" aria-hidden="true" />
            {win.days_left !== null && win.days_left < 0 && win.resubmit_only ? (
              <span>
                {t("studentFinalReportCard.deadline.passedResubmit", { date: deadlineText })}
              </span>
            ) : (
              <>
                <span>{t("studentFinalReportCard.deadline.until", { date: deadlineText })}</span>
                {win.days_left !== null && win.days_left >= 0 && (
                  <span className="font-medium text-foreground">
                    ·{" "}
                    {win.days_left === 0
                      ? t("studentFinalReportCard.deadline.lastDay")
                      : t("studentFinalReportCard.deadline.daysLeft", { n: win.days_left })}
                  </span>
                )}
              </>
            )}
          </div>
        )}

        {!isPending && blocked && win?.reason && (
          <Alert>
            <AlertDescription className="space-y-1 text-sm">
              <div>{win.reason}</div>
              <div className="text-muted-foreground">
                {t("studentFinalReportCard.deadline.contactSupervisor")}
              </div>
            </AlertDescription>
          </Alert>
        )}

        <ConfirmDialog
          open={confirmDelete}
          variant="destructive"
          title={t("studentFinalReportCard.deleteConfirmTitle")}
          description={t("studentFinalReportCard.deleteConfirmDesc")}
          confirmText={t("studentFinalReportCard.delete")}
          isPending={del.isPending}
          onConfirm={() => void handleDelete()}
          onClose={() => setConfirmDelete(false)}
        />

        {!isPending && canUpload && (
          <div className="space-y-3 border-t border-border pt-3">
            <div>
              <Label htmlFor="final-report-title">
                {t("studentFinalReportCard.reportTitleLabel")}
              </Label>
              <Input
                id="final-report-title"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                maxLength={500}
              />
            </div>
            <div>
              <Label>{t("studentFinalReportCard.fileLabel")} *</Label>
              <input
                ref={fileRef}
                type="file"
                accept=".pdf,.ppt,.pptx"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) handleFile(f);
                  e.target.value = "";
                }}
              />
              {fileUpload.state ? (
                <UploadProgressCard state={fileUpload.state} onCancel={fileUpload.cancel} />
              ) : attachment ? (
                <div className="flex items-center gap-2 rounded-md border border-border bg-muted/30 p-2">
                  <FileText className="h-4 w-4 shrink-0 text-muted-foreground" />
                  <div className="flex-1 min-w-0">
                    <div className="truncate text-sm">{attachment.name}</div>
                    <div className="text-xs text-muted-foreground">
                      {(attachment.size / 1024).toFixed(1)} KB
                    </div>
                  </div>
                  <Button size="sm" variant="ghost" onClick={() => setAttachment(null)}>
                    {t("studentFinalReportCard.removeFile")}
                  </Button>
                </div>
              ) : (
                <>
                  <Button
                    variant="outline"
                    className="h-20 w-full border-dashed"
                    onClick={() => fileRef.current?.click()}
                    disabled={busy}
                  >
                    <Upload className="h-5 w-5" />
                    {t("studentFinalReportCard.chooseFile")}
                  </Button>
                  <UploadLimitHint maxBytes={maxBytes} />
                </>
              )}
            </div>
            <Button className="w-full" onClick={handleSubmit} disabled={busy || !attachment}>
              {submit.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
              {report ? t("studentFinalReportCard.resubmit") : t("studentFinalReportCard.submit")}
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
