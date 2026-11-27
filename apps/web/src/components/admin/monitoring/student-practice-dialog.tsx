import { CalendarDays, Download, Eye, FileIcon, Loader2 } from "lucide-react";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { StudentAttendanceDialog } from "@/components/admin/attendance/student-attendance-dialog";
import { percentTone } from "@/components/admin/monitoring/percent-tone";
import { JournalStatusBadge, TaskStatusBadge } from "@/components/admin/tasks/task-status-badge";
import { formatTashkentDate } from "@/components/attendance/attendance-date-utils";
import { FilePreviewModal } from "@/components/file-preview-modal";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Progress } from "@/components/ui/progress";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { dateLocale } from "@/i18n";
import { useAssignmentTasks, useJournal, useLessonAnalyses } from "@/lib/api/tasks";
import type { AttendanceSummaryRow, TaskAttachment } from "@/lib/api/types";
import { downloadAttachment } from "@/lib/api/uploads";

type Props = {
  row: AttendanceSummaryRow | null;
  onClose: () => void;
};

type FileRow = { key: string; file: TaskAttachment; source: string; sourceTitle: string };

function fmtSize(bytes: number | undefined): string {
  if (bytes === undefined) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/**
 * Monitoring → Amaliyotlar: talaba amaliyoti haqida FAQAT KO'RISH oynasi (2026-11-26).
 * Davomat foizi (bugungacha), bajarilgan ishlar (topshiriq/kundalik/dars tahlili) va
 * barcha yuklangan fayllar. Baholash/tahrirlash amallari yo'q — ular Biriktirishlar sahifasida.
 */
export function StudentPracticeDialog({ row, onClose }: Props) {
  const { t } = useTranslation();
  const locale = dateLocale();
  const [tab, setTab] = useState("attendance");
  const [calendarOpen, setCalendarOpen] = useState(false);
  const [preview, setPreview] = useState<TaskAttachment | null>(null);
  const [downloading, setDownloading] = useState<string | null>(null);

  const aid = row?.assignment_id ?? null;
  const tasks = useAssignmentTasks(aid);
  const journal = useJournal(aid);
  const analyses = useLessonAnalyses(aid);

  const files = useMemo<FileRow[]>(() => {
    const out: FileRow[] = [];
    for (const task of tasks.data ?? []) {
      task.attachments.forEach((f, i) =>
        out.push({
          key: `task-${task.id}-${i}`,
          file: f,
          source: t("monitoringPractices.dialog.sourceTask"),
          sourceTitle: task.template_title,
        }),
      );
    }
    for (const j of journal.data ?? []) {
      j.attachments.forEach((f, i) =>
        out.push({
          key: `journal-${j.id}-${i}`,
          file: f,
          source: t("monitoringPractices.dialog.sourceJournal"),
          sourceTitle: formatTashkentDate(j.date, locale),
        }),
      );
    }
    for (const a of analyses.data ?? []) {
      a.attachments.forEach((f, i) =>
        out.push({
          key: `analysis-${a.id}-${i}`,
          file: f,
          source: t("monitoringPractices.dialog.sourceAnalysis"),
          sourceTitle: `${a.subject} · ${formatTashkentDate(a.date, locale)}`,
        }),
      );
    }
    return out;
  }, [tasks.data, journal.data, analyses.data, t, locale]);

  const workLoading = tasks.isPending || journal.isPending || analyses.isPending;
  const workError = tasks.error ?? journal.error ?? analyses.error;
  const taskList = tasks.data ?? [];
  const approvedTasks = taskList.filter((x) => x.status === "approved").length;

  const handleDownload = async (key: string, file: TaskAttachment) => {
    setDownloading(key);
    try {
      await downloadAttachment(file);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("common.error"));
    } finally {
      setDownloading(null);
    }
  };

  const close = () => {
    setTab("attendance");
    onClose();
  };

  const percent = row?.attendance_percent ?? null;

  return (
    <>
      <Dialog open={!!row && !calendarOpen} onOpenChange={(o) => !o && close()}>
        <DialogContent className="max-h-[92dvh] overflow-y-auto sm:max-w-3xl">
          {row && (
            <>
              <DialogHeader>
                <DialogTitle>{row.student_full_name}</DialogTitle>
                <DialogDescription className="space-y-0.5 text-xs">
                  <span className="block">
                    {[row.student_hemis_id, row.group_name, row.faculty_name]
                      .filter(Boolean)
                      .join(" · ")}
                  </span>
                  <span className="block">
                    {row.practice_type_name} · {row.organization_name ?? row.area_name ?? "—"}
                    {" · "}
                    {t("common.supervisor")}: {row.supervisor_full_name ?? "—"}
                  </span>
                  <span className="block">
                    {formatTashkentDate(row.start_date, locale)} —{" "}
                    {formatTashkentDate(row.end_date, locale)}
                  </span>
                </DialogDescription>
              </DialogHeader>

              <Tabs value={tab} onValueChange={setTab}>
                <TabsList className="h-auto flex-wrap">
                  <TabsTrigger value="attendance">
                    {t("monitoringPractices.dialog.tabAttendance")}
                  </TabsTrigger>
                  <TabsTrigger value="work">
                    {t("monitoringPractices.dialog.tabWork")}
                    {tasks.data ? ` (${approvedTasks}/${taskList.length})` : ""}
                  </TabsTrigger>
                  <TabsTrigger value="files">
                    {t("monitoringPractices.dialog.tabFiles")}
                    {!workLoading ? ` (${files.length})` : ""}
                  </TabsTrigger>
                </TabsList>

                {/* Davomat */}
                <TabsContent value="attendance" className="space-y-4">
                  <div className="rounded-lg border border-border p-4">
                    <div className="flex items-end justify-between gap-2">
                      <div>
                        <div className="text-xs text-muted-foreground">
                          {t("monitoringPractices.progress")}
                        </div>
                        <div className={`text-4xl font-black ${percentTone(percent)}`}>
                          {percent !== null ? `${percent}%` : "—"}
                        </div>
                      </div>
                      <div className="text-right text-xs text-muted-foreground">
                        {row.expected_days_to_date !== null
                          ? t("monitoringPractices.expectedDays", {
                              n: row.expected_days_to_date,
                            })
                          : t("monitoringPractices.noWeekdays")}
                      </div>
                    </div>
                    <Progress value={percent ?? 0} className="mt-3 h-2" />
                    <p className="mt-2 text-xs text-muted-foreground">
                      {t("monitoringPractices.progressHint")}
                    </p>
                  </div>
                  <div className="grid grid-cols-3 gap-2 text-center">
                    <div className="rounded-lg border border-border p-3">
                      <div className="text-xs text-muted-foreground">
                        {t("monitoringPractices.green")}
                      </div>
                      <div className="text-2xl font-bold text-success">{row.green_count}</div>
                    </div>
                    <div className="rounded-lg border border-border p-3">
                      <div className="text-xs text-muted-foreground">
                        {t("monitoringPractices.red")}
                      </div>
                      <div className="text-2xl font-bold text-destructive">{row.red_count}</div>
                    </div>
                    <div className="rounded-lg border border-border p-3">
                      <div className="text-xs text-muted-foreground">
                        {t("monitoringPractices.pending")}
                      </div>
                      <div className="text-2xl font-bold text-amber-600 dark:text-amber-400">
                        {row.pending_count}
                      </div>
                    </div>
                  </div>
                  <Button variant="outline" size="sm" onClick={() => setCalendarOpen(true)}>
                    <CalendarDays className="h-4 w-4" />
                    {t("monitoringPractices.dialog.openCalendar")}
                  </Button>
                </TabsContent>

                {/* Bajarilgan ishlar */}
                <TabsContent value="work" className="space-y-4">
                  {workLoading && (
                    <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
                  )}
                  {workError && (
                    <Alert variant="destructive">
                      <AlertDescription>{workError.message}</AlertDescription>
                    </Alert>
                  )}
                  {!workLoading && !workError && (
                    <>
                      <WorkSection
                        title={t("monitoringPractices.dialog.tasks")}
                        empty={!taskList.length}
                      >
                        {taskList.map((task) => (
                          <li key={task.id} className="flex items-start justify-between gap-2 py-2">
                            <div className="min-w-0">
                              <div className="text-sm">{task.template_title}</div>
                              <div className="text-xs text-muted-foreground">
                                {task.points_earned !== null
                                  ? t("monitoringPractices.dialog.points", {
                                      earned: task.points_earned,
                                      max: task.template_points,
                                    })
                                  : t("monitoringPractices.dialog.maxPoints", {
                                      max: task.template_points,
                                    })}
                                {task.attachments.length > 0 &&
                                  ` · ${t("monitoringPractices.dialog.fileCount", { n: task.attachments.length })}`}
                              </div>
                            </div>
                            <TaskStatusBadge status={task.status} />
                          </li>
                        ))}
                      </WorkSection>
                      <WorkSection
                        title={t("monitoringPractices.dialog.journals")}
                        empty={!(journal.data ?? []).length}
                      >
                        {(journal.data ?? []).map((j) => (
                          <li key={j.id} className="flex items-center justify-between gap-2 py-2">
                            <span className="text-sm">{formatTashkentDate(j.date, locale)}</span>
                            <JournalStatusBadge status={j.status} />
                          </li>
                        ))}
                      </WorkSection>
                      <WorkSection
                        title={t("monitoringPractices.dialog.analyses")}
                        empty={!(analyses.data ?? []).length}
                      >
                        {(analyses.data ?? []).map((a) => (
                          <li key={a.id} className="flex items-center justify-between gap-2 py-2">
                            <span className="min-w-0 text-sm">
                              {a.subject}
                              <span className="text-xs text-muted-foreground">
                                {" · "}
                                {formatTashkentDate(a.date, locale)}
                              </span>
                            </span>
                            <JournalStatusBadge status={a.status} />
                          </li>
                        ))}
                      </WorkSection>
                    </>
                  )}
                </TabsContent>

                {/* Fayllar */}
                <TabsContent value="files" className="space-y-2">
                  {workLoading && (
                    <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
                  )}
                  {!workLoading && files.length === 0 && (
                    <p className="text-sm text-muted-foreground">
                      {t("monitoringPractices.dialog.noFiles")}
                    </p>
                  )}
                  {files.length > 0 && (
                    <ul className="divide-y divide-border rounded-lg border border-border">
                      {files.map((f) => (
                        <li key={f.key} className="flex items-center gap-2 px-3 py-2">
                          <FileIcon className="h-4 w-4 shrink-0 text-muted-foreground" />
                          <div className="min-w-0 flex-1">
                            <div className="truncate text-sm">{f.file.name}</div>
                            <div className="truncate text-xs text-muted-foreground">
                              {f.source}: {f.sourceTitle}
                              {f.file.size !== undefined ? ` · ${fmtSize(f.file.size)}` : ""}
                            </div>
                          </div>
                          <Button
                            size="icon"
                            variant="ghost"
                            className="h-8 w-8"
                            onClick={() => setPreview(f.file)}
                            title={t("monitoringPractices.dialog.preview")}
                            aria-label={t("monitoringPractices.dialog.preview")}
                          >
                            <Eye className="h-4 w-4" />
                          </Button>
                          <Button
                            size="icon"
                            variant="ghost"
                            className="h-8 w-8"
                            disabled={downloading === f.key}
                            onClick={() => void handleDownload(f.key, f.file)}
                            title={t("monitoringPractices.dialog.download")}
                            aria-label={t("monitoringPractices.dialog.download")}
                          >
                            {downloading === f.key ? (
                              <Loader2 className="h-4 w-4 animate-spin" />
                            ) : (
                              <Download className="h-4 w-4" />
                            )}
                          </Button>
                        </li>
                      ))}
                    </ul>
                  )}
                </TabsContent>
              </Tabs>
            </>
          )}
        </DialogContent>
      </Dialog>

      <StudentAttendanceDialog
        row={calendarOpen ? row : null}
        onClose={() => setCalendarOpen(false)}
      />
      <FilePreviewModal attachment={preview} onClose={() => setPreview(null)} />
    </>
  );
}

function WorkSection({
  title,
  empty,
  children,
}: {
  title: string;
  empty: boolean;
  children: React.ReactNode;
}) {
  const { t } = useTranslation();
  return (
    <section>
      <h3 className="mb-1 text-sm font-semibold">{title}</h3>
      {empty ? (
        <p className="text-xs text-muted-foreground">{t("monitoringPractices.dialog.empty")}</p>
      ) : (
        <ul className="divide-y divide-border rounded-lg border border-border px-3">{children}</ul>
      )}
    </section>
  );
}
