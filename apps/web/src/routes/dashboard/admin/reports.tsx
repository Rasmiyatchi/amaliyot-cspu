import {
  CheckCircle2,
  Clock,
  Download,
  FileCheck2,
  FileText,
  Loader2,
  XCircle,
} from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { GroupSearchSelect } from "@/components/admin/assignments/group-search-select";
import { PreviousFilesList, ReturnReportButton } from "@/components/reports/report-actions";
import { canReturnReport } from "@/components/reports/report-rules";
import {
  ReportSemesterSwitch,
  type ReportSemesterView,
} from "@/components/reports/report-semester-switch";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { useDebounce } from "@/hooks/use-debounce";
import { useAcademicYears, useDirections, useFaculties } from "@/lib/api/academic";
import { downloadExport } from "@/lib/api/exports";
import {
  useFinalReports,
  useReturnFinalReport,
  useReviewFinalReport,
  type FinalReport,
  type FinalReportFilters,
  type FinalReportStatus,
} from "@/lib/api/final-reports";
import { downloadAttachment } from "@/lib/api/uploads";
import type { UUID } from "@/lib/api/types";
import { useAuthStore } from "@/stores/auth";

const ALL = "__all__";

const STATUS_LABEL: Record<FinalReportStatus, string> = {
  draft: "adminReports.status.draft",
  submitted: "adminReports.status.submitted",
  approved: "adminReports.status.approved",
  rejected: "adminReports.status.rejected",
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

async function downloadReportFile(report: FinalReport, fallback: string) {
  try {
    await downloadAttachment(report.file_attachment);
  } catch (e) {
    toast.error(e instanceof Error ? e.message : fallback);
  }
}

function ReviewDialog({
  report,
  onClose,
}: {
  report: FinalReport | null;
  onClose: () => void;
}) {
  return (
    <Dialog open={!!report} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-xl">
        {/* `key` — boshqa hisobot ochilganda oldingi izoh qolib ketmasin */}
        {report && <ReviewForm key={report.id} report={report} onClose={onClose} />}
      </DialogContent>
    </Dialog>
  );
}

function ReviewForm({ report, onClose }: { report: FinalReport; onClose: () => void }) {
  const { t } = useTranslation();
  const [note, setNote] = useState("");
  const review = useReviewFinalReport();

  const handle = async (approve: boolean) => {
    if (!approve && note.trim().length < 3) {
      toast.error(t("adminReports.rejectReasonRequired"));
      return;
    }
    try {
      await review.mutateAsync({
        id: report.id,
        data: { approve, note: note.trim() || null },
      });
      toast.success(
        approve ? t("adminReports.approvedToast") : t("adminReports.rejectedToast"),
      );
      onClose();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("common.error"));
    }
  };

  return (
    <>
      <DialogHeader>
        <DialogTitle>{t("adminReports.reviewDialog.title")}</DialogTitle>
        <DialogDescription>
          {report.student_full_name} · {report.practice_type_name}
        </DialogDescription>
      </DialogHeader>

      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-2 rounded-md border border-border bg-muted/30 p-3">
          <FileText className="h-4 w-4 shrink-0 text-muted-foreground" />
          <div className="min-w-0 flex-1">
            <div className="truncate text-sm font-medium">{report.title}</div>
            <div className="truncate text-xs text-muted-foreground">
              {report.file_attachment.name}
            </div>
          </div>
          <Button
            size="sm"
            variant="outline"
            onClick={() => downloadReportFile(report, t("common.downloadError"))}
          >
            <Download className="h-4 w-4" />
            {t("common.download")}
          </Button>
        </div>

        <div>
          <Label htmlFor="report-review-note">{t("adminReports.reviewDialog.noteLabel")}</Label>
          <Textarea
            id="report-review-note"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            rows={3}
            placeholder={t("adminReports.reviewDialog.notePlaceholder")}
          />
        </div>
      </div>

      <DialogFooter className="flex-wrap gap-2">
        <Button
          variant="outline"
          className="text-destructive hover:bg-destructive/10"
          onClick={() => handle(false)}
          disabled={review.isPending}
        >
          <XCircle className="h-4 w-4" />
          {t("common.reject")}
        </Button>
        <Button onClick={() => handle(true)} disabled={review.isPending}>
          {review.isPending ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <CheckCircle2 className="h-4 w-4" />
          )}
          {t("common.approve")}
        </Button>
      </DialogFooter>
    </>
  );
}

function ReportsList({
  status,
  filters,
}: {
  status?: FinalReportStatus;
  filters: FinalReportFilters;
}) {
  const { t } = useTranslation();
  const { data, isPending, error } = useFinalReports(status, filters);
  const [reviewing, setReviewing] = useState<FinalReport | null>(null);
  const role = useAuthStore((s) => s.user?.role);
  const returnReport = useReturnFinalReport();

  if (isPending) {
    return (
      <div className="flex h-32 items-center justify-center">
        <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
      </div>
    );
  }
  if (error) {
    return (
      <Alert variant="destructive">
        <AlertDescription>{error.message}</AlertDescription>
      </Alert>
    );
  }
  if (!data || data.length === 0) {
    return (
      <EmptyState
        icon={FileCheck2}
        title={t("adminReports.emptyTitle")}
        description={
          status === "submitted"
            ? t("adminReports.emptySubmitted")
            : t("adminReports.emptyStatus")
        }
        accent="muted"
      />
    );
  }

  return (
    <>
      <div className="grid gap-3 md:grid-cols-2">
        {data.map((r) => (
          <Card key={r.id} className="card-hover">
            <CardHeader className="pb-3">
              <CardTitle className="flex items-start gap-3 text-base">
                <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
                  <FileText className="h-4 w-4" />
                </div>
                <div className="flex-1 min-w-0">
                  <div className="leading-snug">{r.student_full_name ?? "—"}</div>
                  <div className="mt-0.5 text-xs font-normal text-muted-foreground">
                    {[r.group_name, r.practice_type_name].filter(Boolean).join(" · ") || "—"}
                  </div>
                </div>
                <StatusBadge status={r.status} />
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div className="text-sm font-medium">{r.title}</div>
                {r.final_grade != null && (
                  <Badge variant={r.credit_earned ? "success" : "secondary"} className="shrink-0">
                    {t("adminReports.ballValue", { value: r.final_grade })}
                  </Badge>
                )}
              </div>
              <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
                <span className="truncate">{r.file_attachment.name}</span>
                <span className="shrink-0">
                  {(r.file_attachment.size / 1024).toFixed(1)} KB
                </span>
              </div>
              {r.reviewer_note && (
                <div className="rounded-md bg-muted/40 p-2 text-xs text-muted-foreground">
                  <span className="font-medium">{t("common.note")}:</span> {r.reviewer_note}
                </div>
              )}
              <PreviousFilesList files={r.previous_files} />
              <div className="flex flex-wrap gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => downloadReportFile(r, t("common.downloadError"))}
                  className="flex-1"
                >
                  <Download className="h-4 w-4" />
                  {t("common.download")}
                </Button>
                {(r.status === "submitted" || r.status === "rejected") && (
                  <Button size="sm" onClick={() => setReviewing(r)}>
                    {t("adminReports.review")}
                  </Button>
                )}
                {canReturnReport(r, role) && (
                  <ReturnReportButton
                    isPending={returnReport.isPending}
                    onReturn={(reason) => returnReport.mutateAsync({ id: r.id, reason })}
                  />
                )}
              </div>
            </CardContent>
          </Card>
        ))}
      </div>
      <ReviewDialog report={reviewing} onClose={() => setReviewing(null)} />
    </>
  );
}

export function ReportsPage() {
  const { t } = useTranslation();
  const [tab, setTab] = useState<string>("submitted");
  const [academicYearId, setAcademicYearId] = useState<UUID | undefined>(undefined);
  const [facultyId, setFacultyId] = useState<UUID | undefined>(undefined);
  const [directionId, setDirectionId] = useState<UUID | undefined>(undefined);
  const [groupId, setGroupId] = useState<UUID | undefined>(undefined);
  const [course, setCourse] = useState<number | undefined>(undefined);
  const [searchInput, setSearchInput] = useState("");
  const search = useDebounce(searchInput, 300);
  const [semesterView, setSemesterView] = useState<ReportSemesterView>("all");
  const semester = semesterView === "all" ? undefined : semesterView;

  const academicYears = useAcademicYears();
  const faculties = useFaculties();
  const directions = useDirections(facultyId);

  const filters: FinalReportFilters = {
    academic_year_id: academicYearId,
    faculty_id: facultyId,
    direction_id: directionId,
    group_id: groupId,
    course,
    search: search || undefined,
    semester,
  };

  const [exporting, setExporting] = useState(false);
  const handleExport = async () => {
    setExporting(true);
    try {
      await downloadExport("final-reports", {
        academic_year_id: academicYearId,
        status: tab === "all" ? undefined : tab,
        faculty_id: facultyId,
        direction_id: directionId,
        group_id: groupId,
        course,
        search: search || undefined,
        semester,
      });
      toast.success(t("common.csvDownloaded"));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("common.error"));
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="container max-w-6xl py-8">
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-primary/10">
            <FileCheck2 className="h-5 w-5 text-primary" />
          </div>
          <div>
            <h1 className="text-2xl font-semibold">{t("adminReports.title")}</h1>
            <p className="text-sm text-muted-foreground">
              {t("adminReports.subtitle")}
            </p>
          </div>
        </div>
        <Button variant="outline" onClick={handleExport} disabled={exporting}>
          {exporting ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Download className="h-4 w-4" />
          )}
          {t("adminReports.csvExport")}
        </Button>
      </div>

      <ReportSemesterSwitch value={semesterView} onChange={setSemesterView} />

      {/* Filtrlar (fakultet → yo'nalish → guruh) */}
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Input
          placeholder={t("adminReports.searchPlaceholder")}
          aria-label={t("adminReports.searchPlaceholder")}
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
          className="w-full sm:min-w-[220px] sm:max-w-xs"
        />
        <Select
          value={academicYearId ?? ALL}
          onValueChange={(v) => setAcademicYearId(v === ALL ? undefined : (v as UUID))}
        >
          <SelectTrigger className="w-full sm:w-[180px]" aria-label={t("common.academicYear")}>
            <SelectValue placeholder={t("common.academicYear")} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>{t("common.allYears")}</SelectItem>
            {(academicYears.data ?? []).map((y) => (
              <SelectItem key={y.id} value={y.id}>
                {y.name}
                {y.is_active ? t("common.activeSuffix") : ""}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select
          value={facultyId ?? ALL}
          onValueChange={(v) => {
            setFacultyId(v === ALL ? undefined : (v as UUID));
            setDirectionId(undefined);
            setGroupId(undefined);
          }}
        >
          <SelectTrigger className="w-full sm:w-[200px]" aria-label={t("common.faculty")}>
            <SelectValue placeholder={t("common.faculty")} />
          </SelectTrigger>
          <SelectContent className="max-h-[300px]">
            <SelectItem value={ALL}>{t("adminReports.allFaculties")}</SelectItem>
            {(faculties.data?.items ?? []).map((f) => (
              <SelectItem key={f.id} value={f.id}>
                {f.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select
          value={directionId ?? ALL}
          onValueChange={(v) => {
            setDirectionId(v === ALL ? undefined : (v as UUID));
            setGroupId(undefined);
          }}
        >
          <SelectTrigger className="w-full sm:w-[200px]" aria-label={t("common.direction")}>
            <SelectValue placeholder={t("common.direction")} />
          </SelectTrigger>
          <SelectContent className="max-h-[300px]">
            <SelectItem value={ALL}>{t("adminReports.allDirections")}</SelectItem>
            {(directions.data?.items ?? []).map((d) => (
              <SelectItem key={d.id} value={d.id}>
                {d.code} — {d.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <div className="w-full sm:w-[200px]">
          <GroupSearchSelect
            value={groupId ?? ""}
            onValueChange={(v) => setGroupId(v ? (v as UUID) : undefined)}
            directionId={directionId}
            course={course}
            placeholder={t("adminReports.allGroups")}
            noneLabel={t("adminReports.allGroups")}
          />
        </div>
        <Select
          value={course !== undefined ? String(course) : ALL}
          onValueChange={(v) => {
            setCourse(v === ALL ? undefined : Number(v));
            setGroupId(undefined);
          }}
        >
          <SelectTrigger className="w-full sm:w-[130px]" aria-label={t("common.course")}>
            <SelectValue placeholder={t("common.course")} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>{t("adminReports.allCourses")}</SelectItem>
            {[1, 2, 3, 4, 5].map((c) => (
              <SelectItem key={c} value={String(c)}>
                {t("common.courseN", { n: c })}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      <Tabs value={tab} onValueChange={setTab}>
        <TabsList className="h-auto flex-wrap">
          <TabsTrigger value="submitted">{t("adminReports.status.submitted")}</TabsTrigger>
          <TabsTrigger value="approved">{t("adminReports.status.approved")}</TabsTrigger>
          <TabsTrigger value="rejected">{t("adminReports.status.rejected")}</TabsTrigger>
          <TabsTrigger value="all">{t("adminReports.tabs.all")}</TabsTrigger>
        </TabsList>
        <TabsContent value="submitted">
          <ReportsList status="submitted" filters={filters} />
        </TabsContent>
        <TabsContent value="approved">
          <ReportsList status="approved" filters={filters} />
        </TabsContent>
        <TabsContent value="rejected">
          <ReportsList status="rejected" filters={filters} />
        </TabsContent>
        <TabsContent value="all">
          <ReportsList filters={filters} />
        </TabsContent>
      </Tabs>
    </div>
  );
}
