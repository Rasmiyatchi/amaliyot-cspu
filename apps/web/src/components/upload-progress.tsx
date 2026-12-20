import { FileText, X } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { formatFileSize, type FileUploadState } from "@/lib/upload";
import { cn } from "@/lib/utils";

type Props = {
  state: FileUploadState;
  onCancel: () => void;
  className?: string;
};

/**
 * Yuklanayotgan fayl kartasi (2026-12-20): nomi, qancha yuborilgani, jarayon chizig'i,
 * qayta urinish holati va «Bekor qilish». Sekin internetda talaba sahifa qotib qoldi deb
 * o'ylamasin.
 */
export function UploadProgressCard({ state, onCancel, className }: Props) {
  const { t } = useTranslation();
  const { file, progress } = state;
  const phase = progress?.phase ?? "uploading";
  const percent = progress?.percent ?? 0;
  const attempt = progress?.attempt ?? 1;

  let status: string;
  if (phase === "retrying") {
    status = t("upload.retrying", { attempt, max: progress?.maxAttempts ?? attempt });
  } else if (phase === "processing") {
    status = t("upload.processing");
  } else if (attempt > 1) {
    status = t("upload.uploadingAttempt", { attempt, max: progress?.maxAttempts ?? attempt });
  } else {
    status = t("upload.uploading");
  }
  const sizeText =
    phase === "uploading" && progress
      ? `${formatFileSize(progress.loaded)} / ${formatFileSize(file.size)} · ${percent}%`
      : formatFileSize(file.size);

  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        "space-y-2 rounded-md border border-border bg-muted/30 p-2.5 sm:p-3 min-w-0",
        className,
      )}
    >
      <div className="flex items-center gap-2 min-w-0">
        <FileText className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
        <div className="flex-1 min-w-0">
          <div className="truncate text-xs sm:text-sm font-medium">{file.name}</div>
          <div className="text-[11px] sm:text-xs text-muted-foreground break-words">
            {status} · {sizeText}
          </div>
        </div>
        <Button
          type="button"
          size="sm"
          variant="ghost"
          className="h-7 shrink-0 gap-1 px-2 text-xs"
          onClick={onCancel}
        >
          <X className="h-3.5 w-3.5" aria-hidden="true" />
          {t("upload.cancel")}
        </Button>
      </div>
      <Progress
        value={phase === "retrying" ? 0 : percent}
        className="h-1.5"
        aria-label={status}
      />
    </div>
  );
}

/** «Eng katta hajm: 20 MB» — yuklash tugmasi ostida (chegara ma'lum bo'lsa). */
export function UploadLimitHint({
  maxBytes,
  className,
}: {
  maxBytes: number | null;
  className?: string;
}) {
  const { t } = useTranslation();
  if (!maxBytes) return null;
  return (
    <p className={cn("mt-1 text-[11px] sm:text-xs text-muted-foreground", className)}>
      {t("upload.limitHint", { max: formatFileSize(maxBytes) })}
    </p>
  );
}
