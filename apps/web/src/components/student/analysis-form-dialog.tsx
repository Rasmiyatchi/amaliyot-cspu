import { FileText, Loader2, Save, Upload } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { toTashkentDateStr, todayStr } from "@/components/attendance/attendance-date-utils";
import { describeRequestError } from "@/components/attendance/request-error";
import { UploadLimitHint, UploadProgressCard } from "@/components/upload-progress";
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
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { uploadStandaloneFile } from "@/lib/api/documents";
import { useCreateLessonAnalysis, useUpdateLessonAnalysis } from "@/lib/api/tasks";
import type { Attachment } from "@/lib/api/uploads";
import { isUploadCancelled, useFileUpload, useUploadLimit } from "@/lib/upload";
import type { LessonAnalysis, UUID } from "@/lib/api/types";

const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

type Props = {
  open: boolean;
  assignmentId: UUID;
  analysis: LessonAnalysis | null;
  onClose: () => void;
};

export function LessonAnalysisFormDialog({ open, assignmentId, analysis, onClose }: Props) {
  const { t } = useTranslation();
  // Toshkent sanasi: 00:00–05:00 oralig'ida UTC sanasi hali kecha bo'ladi
  const [date, setDate] = useState<string>(todayStr);
  const [subject, setSubject] = useState("");
  const [teacher, setTeacher] = useState("");
  const [gradeLevel, setGradeLevel] = useState("");
  const [quarter, setQuarter] = useState("1");
  const [attachments, setAttachments] = useState<Attachment[]>([]);
  const fileUpload = useFileUpload();
  const maxBytes = useUploadLimit();
  const uploading = fileUpload.isUploading;
  const fileInputRef = useRef<HTMLInputElement>(null);

  const create = useCreateLessonAnalysis();
  const update = useUpdateLessonAnalysis();

  const isEdit = !!analysis;
  const isApproved = analysis?.status === "approved";

  useEffect(() => {
    if (!open) return;
    if (analysis) {
      setDate(toTashkentDateStr(analysis.date));
      setSubject(analysis.subject);
      setTeacher(analysis.teacher_name);
      setGradeLevel(analysis.grade_level ?? "");
      setQuarter(String(analysis.quarter));
      setAttachments((analysis.attachments ?? []) as Attachment[]);
    } else {
      setDate(todayStr());
      setSubject("");
      setTeacher("");
      setGradeLevel("");
      setQuarter("1");
      setAttachments([]);
    }
  }, [open, analysis]);

  const handleFile = async (file: File) => {
    try {
      const att = await fileUpload.run(file, (control) =>
        uploadStandaloneFile(file, { ...control, maxBytes }),
      );
      setAttachments((prev) => [...prev, att]);
      toast.success(t("studentAnalysisFormDialog.pdfUploaded"));
    } catch (e) {
      if (isUploadCancelled(e)) return;
      toast.error(describeRequestError(e, t, "studentAnalysisFormDialog.uploadError"));
    }
  };

  const removeAttachment = (id: string) => {
    setAttachments((prev) => prev.filter((a) => a.id !== id));
  };

  const handleSave = async () => {
    if (subject.trim().length < 1 || teacher.trim().length < 1) {
      toast.error(t("studentAnalysisFormDialog.requiredFields"));
      return;
    }
    if (attachments.length === 0) {
      toast.error(t("studentAnalysisFormDialog.pdfRequired"));
      return;
    }
    // Bo'sh sana `new Date(...)`ni yaroqsiz qiladi (toISOString xato tashlaydi)
    if (!DATE_RE.test(date)) {
      toast.error(t("studentAnalysisFormDialog.dateRequired"));
      return;
    }

    const base = {
      date: new Date(date + "T12:00:00Z").toISOString(),
      subject: subject.trim(),
      teacher_name: teacher.trim(),
      grade_level: gradeLevel.trim() || null,
      quarter: Number(quarter),
      attachments,
    };

    try {
      if (isEdit && analysis) {
        await update.mutateAsync({ id: analysis.id, data: base });
        toast.success(t("common.updated"));
      } else {
        await create.mutateAsync({ assignmentId, data: base });
        toast.success(t("studentAnalysisFormDialog.submittedToast"));
      }
      onClose();
    } catch (e) {
      toast.error(describeRequestError(e, t));
    }
  };

  const busy = create.isPending || update.isPending || uploading;

  return (
    <Dialog open={open} onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-h-[88dvh] sm:max-w-2xl overflow-y-auto">
        <DialogHeader className="pr-6 sm:pr-0 text-left">
          <DialogTitle className="text-base sm:text-lg font-semibold">
            {isEdit
              ? t("studentAnalysisFormDialog.editTitle")
              : t("studentAnalysisFormDialog.newTitle")}
          </DialogTitle>
          <DialogDescription className="text-xs sm:text-sm">
            {t("studentAnalysisFormDialog.subtitle")}
          </DialogDescription>
        </DialogHeader>

        {analysis?.status === "rejected" && analysis.rejection_reason && (
          <Alert variant="destructive" className="py-2.5 px-3">
            <AlertDescription>
              <div className="font-medium text-xs sm:text-sm">
                {t("studentAnalysisFormDialog.rejected")}
              </div>
              <div className="mt-1 text-xs sm:text-sm break-words">{analysis.rejection_reason}</div>
            </AlertDescription>
          </Alert>
        )}

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <Label htmlFor="analysis-date" className="text-xs sm:text-sm">
              {t("common.date")} <span className="text-destructive">*</span>
            </Label>
            <Input
              id="analysis-date"
              type="date"
              value={date}
              onChange={(e) => setDate(e.target.value)}
              disabled={isApproved}
              className="mt-1 text-xs sm:text-sm"
            />
          </div>
          <div>
            <Label htmlFor="analysis-quarter" className="text-xs sm:text-sm">
              {t("studentAnalysisFormDialog.quarter")} <span className="text-destructive">*</span>
            </Label>
            <Select value={quarter} onValueChange={setQuarter} disabled={isApproved}>
              <SelectTrigger id="analysis-quarter" className="mt-1 text-xs sm:text-sm">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="1">
                  {t("studentAnalysisFormDialog.quarterN", { n: 1 })}
                </SelectItem>
                <SelectItem value="2">
                  {t("studentAnalysisFormDialog.quarterN", { n: 2 })}
                </SelectItem>
                <SelectItem value="3">
                  {t("studentAnalysisFormDialog.quarterN", { n: 3 })}
                </SelectItem>
                <SelectItem value="4">
                  {t("studentAnalysisFormDialog.quarterN", { n: 4 })}
                </SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div>
            <Label htmlFor="analysis-grade" className="text-xs sm:text-sm">
              {t("studentAnalysisFormDialog.gradeLevel")}
            </Label>
            <Input
              id="analysis-grade"
              value={gradeLevel}
              onChange={(e) => setGradeLevel(e.target.value)}
              disabled={isApproved}
              placeholder={t("studentAnalysisFormDialog.gradePlaceholder")}
              className="mt-1 text-xs sm:text-sm"
            />
          </div>
          <div>
            <Label htmlFor="analysis-subject" className="text-xs sm:text-sm">
              {t("studentAnalysisFormDialog.subject")} <span className="text-destructive">*</span>
            </Label>
            <Input
              id="analysis-subject"
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
              disabled={isApproved}
              placeholder={t("studentAnalysisFormDialog.subjectPlaceholder")}
              className="mt-1 text-xs sm:text-sm"
            />
          </div>
          <div className="sm:col-span-2">
            <Label htmlFor="analysis-teacher" className="text-xs sm:text-sm">
              {t("studentAnalysisFormDialog.teacher")} <span className="text-destructive">*</span>
            </Label>
            <Input
              id="analysis-teacher"
              value={teacher}
              onChange={(e) => setTeacher(e.target.value)}
              disabled={isApproved}
              placeholder={t("studentAnalysisFormDialog.teacherPlaceholder")}
              className="mt-1 text-xs sm:text-sm"
            />
          </div>
        </div>

        <div>
          <Label className="text-xs sm:text-sm">
            {t("studentAnalysisFormDialog.fileLabel")} <span className="text-destructive">*</span>
          </Label>
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) handleFile(f);
              e.target.value = "";
            }}
          />

          {attachments.length > 0 && (
            <div className="mt-1.5 mb-2 space-y-1.5 min-w-0">
              {attachments.map((att) => (
                <div
                  key={att.id}
                  className="flex items-center gap-2 rounded-md border border-border bg-muted/30 p-2 min-w-0 text-xs sm:text-sm"
                >
                  <FileText className="h-4 w-4 shrink-0 text-muted-foreground" />
                  <div className="flex-1 min-w-0">
                    <div className="truncate font-medium">{att.name}</div>
                    <div className="text-[11px] sm:text-xs text-muted-foreground truncate">
                      {(att.size / 1024).toFixed(1)} KB
                    </div>
                  </div>
                  {!isApproved && (
                    <Button
                      size="sm"
                      variant="ghost"
                      className="shrink-0 h-7 text-xs px-2"
                      onClick={() => removeAttachment(att.id)}
                    >
                      {t("studentAnalysisFormDialog.remove")}
                    </Button>
                  )}
                </div>
              ))}
            </div>
          )}

          {!isApproved && fileUpload.state && (
            <UploadProgressCard
              state={fileUpload.state}
              onCancel={fileUpload.cancel}
              className="mt-1.5"
            />
          )}
          {!isApproved && !fileUpload.state && (
            <>
              <Button
                type="button"
                variant="outline"
                className="mt-1.5 h-16 sm:h-20 w-full border-dashed text-xs sm:text-sm gap-2"
                onClick={() => fileInputRef.current?.click()}
                disabled={busy}
              >
                <Upload className="h-4 w-4 sm:h-5 sm:w-5" />
                {t("studentAnalysisFormDialog.choosePdf")}
              </Button>
              <UploadLimitHint maxBytes={maxBytes} />
            </>
          )}
        </div>

        <DialogFooter className="flex-col-reverse sm:flex-row gap-2 sm:gap-2 pt-2">
          <Button variant="ghost" onClick={onClose} className="w-full sm:w-auto">
            {t("common.close")}
          </Button>
          {!isApproved && (
            <Button
              onClick={handleSave}
              disabled={busy || attachments.length === 0}
              className="w-full sm:w-auto"
            >
              {(create.isPending || update.isPending) && (
                <Loader2 className="h-4 w-4 animate-spin" />
              )}
              <Save className="h-4 w-4" />
              {isEdit ? t("common.save") : t("studentAnalysisFormDialog.submit")}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
