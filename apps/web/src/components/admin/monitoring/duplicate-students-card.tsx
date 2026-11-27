import { AlertTriangle, ArrowRight, CheckCircle2, Copy, GitMerge, Loader2 } from "lucide-react";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { StudentAvatar } from "@/components/admin/students/student-avatar";
import { StudentStatusBadge } from "@/components/admin/students/students-status-badge";
import { formatTashkentDateTime } from "@/components/attendance/attendance-date-utils";
import { describeRequestError } from "@/components/attendance/request-error";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { dateLocale } from "@/i18n";
import {
  useMergePlan,
  useMergeStudents,
  useStudentDuplicates,
  type DuplicateGroup,
  type DuplicateStudent,
} from "@/lib/api/student-duplicates";
import type { UUID } from "@/lib/api/types";
import { cn } from "@/lib/utils";

/** Rejadagi jadval kalitlari → tarjima kaliti (qolganlari "boshqa bog'lanishlar"ga qo'shiladi) */
const MOVE_LABELS: Record<string, string> = {
  practice_assignments: "duplicateStudents.moves.assignments",
  practice_applications: "duplicateStudents.moves.applications",
  inquiries: "duplicateStudents.moves.inquiries",
  student_daily_hours: "duplicateStudents.moves.dailyHours",
  "notifications.user_id": "duplicateStudents.moves.notifications",
  "access_restrictions.user_id": "duplicateStudents.moves.restrictions",
  "inquiry_messages.sender_id": "duplicateStudents.moves.messages",
};

const FILL_LABELS: Record<string, string> = {
  email: "duplicateStudents.fills.email",
  phone: "duplicateStudents.fills.phone",
  avatar_url: "duplicateStudents.fills.avatar",
  device: "duplicateStudents.fills.device",
  gender: "duplicateStudents.fills.gender",
  region: "duplicateStudents.fills.region",
  district: "duplicateStudents.fills.district",
  group_id: "duplicateStudents.fills.group",
};

/** Standart "qoladigan" profil: ko'proq amaliyot, teng bo'lsa — oxirgi kirgan. */
function suggestPrimary(students: DuplicateStudent[]): DuplicateStudent | undefined {
  return [...students].sort((a, b) => {
    const byWork = b.assignments + b.applications - (a.assignments + a.applications);
    if (byWork !== 0) return byWork;
    return (b.last_login_at ?? "").localeCompare(a.last_login_at ?? "");
  })[0];
}

function StudentMini({ s }: { s: DuplicateStudent }) {
  const { t } = useTranslation();
  const locale = dateLocale();
  return (
    <div className="flex min-w-0 gap-3">
      <StudentAvatar student={s} className="h-10 w-10 text-sm" />
      <div className="min-w-0 space-y-0.5 text-xs">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="truncate text-sm font-semibold">{s.full_name}</span>
          <StudentStatusBadge status={s.status} />
          {!s.is_active && (
            <Badge variant="outline" className="text-[10px]">
              {t("duplicateStudents.blocked")}
            </Badge>
          )}
        </div>
        <div className="text-muted-foreground">
          HEMIS: <span className="font-mono">{s.hemis_id}</span> · {t("duplicateStudents.login")}:{" "}
          <span className="font-mono">{s.username}</span>
        </div>
        <div className="text-muted-foreground">
          {[s.faculty_name, s.group_name, s.course ? `${s.course}-kurs` : null]
            .filter(Boolean)
            .join(" · ") || "—"}
        </div>
        <div className="text-muted-foreground">
          {t("duplicateStudents.counts", {
            assignments: s.assignments,
            applications: s.applications,
            inquiries: s.inquiries,
          })}
        </div>
        <div className="text-muted-foreground">
          {t("duplicateStudents.lastLogin")}:{" "}
          {s.last_login_at ? formatTashkentDateTime(s.last_login_at, locale) : "—"}
        </div>
      </div>
    </div>
  );
}

function ChoiceRow({
  s,
  name,
  checked,
  disabled,
  onChange,
}: {
  s: DuplicateStudent;
  name: string;
  checked: boolean;
  disabled?: boolean;
  onChange: () => void;
}) {
  return (
    <label
      className={cn(
        "flex cursor-pointer items-start gap-3 rounded-lg border p-3 transition-colors",
        checked ? "border-primary bg-primary/5" : "border-border hover:border-primary/40",
        disabled && "cursor-not-allowed opacity-50",
      )}
    >
      <input
        type="radio"
        name={name}
        className="mt-1 h-4 w-4 accent-primary"
        checked={checked}
        disabled={disabled}
        onChange={onChange}
      />
      <StudentMini s={s} />
    </label>
  );
}

function MergeDialog({ group, onClose }: { group: DuplicateGroup; onClose: () => void }) {
  const { t } = useTranslation();
  const suggested = useMemo(() => suggestPrimary(group.students), [group.students]);
  // Guruhda doim 2+ profil bo'ladi (backend shuni qaytaradi)
  const [primaryId, setPrimaryId] = useState<UUID>(suggested?.id ?? "");
  const others = group.students.filter((s) => s.id !== primaryId);
  const [secondaryChoice, setSecondaryChoice] = useState<UUID | null>(null);
  const secondaryId =
    secondaryChoice && secondaryChoice !== primaryId ? secondaryChoice : (others[0]?.id ?? null);
  const [ack, setAck] = useState(false);

  const plan = useMergePlan(primaryId, secondaryId);
  const merge = useMergeStudents();
  const secondary = group.students.find((s) => s.id === secondaryId);

  const moves = plan.data?.moves ?? {};
  const known = Object.entries(MOVE_LABELS)
    .map(([key, label]) => [label, moves[key] ?? 0] as const)
    .filter(([, n]) => n > 0);
  const otherCount = Object.entries(moves)
    .filter(([key]) => !(key in MOVE_LABELS))
    .reduce((sum, [, n]) => sum + n, 0);

  const submit = async () => {
    if (!secondaryId) return;
    try {
      await merge.mutateAsync({ primary_id: primaryId, secondary_id: secondaryId });
      toast.success(t("duplicateStudents.mergedToast"));
      onClose();
    } catch (e) {
      toast.error(describeRequestError(e, t, "duplicateStudents.mergeFailed"));
    }
  };

  return (
    <Dialog open onOpenChange={(o) => !o && !merge.isPending && onClose()}>
      <DialogContent className="max-h-[92dvh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <GitMerge className="h-5 w-5 text-primary" />
            {t("duplicateStudents.dialogTitle")}
          </DialogTitle>
          <DialogDescription>{t("duplicateStudents.dialogDesc")}</DialogDescription>
        </DialogHeader>

        <div className="space-y-2">
          <div className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            {t("duplicateStudents.keepLabel")}
          </div>
          {group.students.map((s) => (
            <ChoiceRow
              key={s.id}
              s={s}
              name="primary"
              checked={s.id === primaryId}
              onChange={() => {
                setPrimaryId(s.id);
                setAck(false);
              }}
            />
          ))}
        </div>

        {others.length > 1 && (
          <div className="space-y-2">
            <div className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              {t("duplicateStudents.removeLabel")}
            </div>
            {others.map((s) => (
              <ChoiceRow
                key={s.id}
                s={s}
                name="secondary"
                checked={s.id === secondaryId}
                onChange={() => {
                  setSecondaryChoice(s.id);
                  setAck(false);
                }}
              />
            ))}
          </div>
        )}

        {plan.isPending && (
          <div className="flex h-16 items-center justify-center">
            <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
          </div>
        )}
        {plan.error && (
          <Alert variant="destructive">
            <AlertDescription>
              {describeRequestError(plan.error, t, "duplicateStudents.planFailed")}
            </AlertDescription>
          </Alert>
        )}
        {plan.data && (
          <div className="space-y-3 rounded-lg border border-border bg-muted/30 p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="font-medium">{plan.data.secondary_label}</span>
              <ArrowRight className="h-3.5 w-3.5" />
              <span className="font-semibold text-primary">{plan.data.primary_label}</span>
            </div>
            <div>
              <div className="mb-1 text-xs font-semibold">{t("duplicateStudents.willMove")}</div>
              {known.length === 0 && otherCount === 0 ? (
                <p className="text-xs text-muted-foreground">
                  {t("duplicateStudents.nothingToMove")}
                </p>
              ) : (
                <ul className="list-inside list-disc space-y-0.5 text-xs">
                  {known.map(([label, n]) => (
                    <li key={label}>{t(label, { n })}</li>
                  ))}
                  {otherCount > 0 && (
                    <li>{t("duplicateStudents.moves.other", { n: otherCount })}</li>
                  )}
                </ul>
              )}
            </div>
            {plan.data.fills.length > 0 && (
              <div className="text-xs">
                <span className="font-semibold">{t("duplicateStudents.willFill")}: </span>
                {plan.data.fills.map((f) => t(FILL_LABELS[f] ?? f)).join(", ")}
              </div>
            )}
            {plan.data.daily_hours_dropped > 0 && (
              <p className="text-xs text-amber-600 dark:text-amber-400">
                {t("duplicateStudents.dailyHoursDropped", { n: plan.data.daily_hours_dropped })}
              </p>
            )}
            {plan.data.conflicts.length > 0 && (
              <Alert variant="destructive">
                <AlertTriangle className="h-4 w-4" />
                <AlertDescription className="space-y-1 text-xs">
                  <div className="font-semibold">{t("duplicateStudents.conflictTitle")}</div>
                  <ul className="list-inside list-disc">
                    {plan.data.conflicts.map((c) => (
                      <li key={c}>{c}</li>
                    ))}
                  </ul>
                  <div>{t("duplicateStudents.conflictHint")}</div>
                </AlertDescription>
              </Alert>
            )}
          </div>
        )}

        {plan.data?.can_merge && secondary && (
          <Alert className="border-amber-500/30 bg-amber-500/5">
            <AlertTriangle className="h-4 w-4 text-amber-600" />
            <AlertDescription className="space-y-2 text-xs">
              <div>
                {t("duplicateStudents.warning", {
                  name: secondary.full_name,
                  hemis: secondary.hemis_id,
                  login: secondary.username,
                })}
              </div>
              <div className="text-muted-foreground">{t("duplicateStudents.hemisNote")}</div>
              <label className="flex cursor-pointer items-center gap-2 font-medium">
                <input
                  type="checkbox"
                  className="h-4 w-4 accent-primary"
                  checked={ack}
                  onChange={(e) => setAck(e.target.checked)}
                />
                {t("duplicateStudents.ack")}
              </label>
            </AlertDescription>
          </Alert>
        )}

        <DialogFooter className="gap-2">
          <Button variant="ghost" onClick={onClose} disabled={merge.isPending}>
            {t("common.cancel")}
          </Button>
          <Button
            onClick={() => void submit()}
            disabled={!plan.data?.can_merge || !ack || merge.isPending || plan.isFetching}
          >
            {merge.isPending ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <GitMerge className="h-4 w-4" />
            )}
            {t("duplicateStudents.mergeAction")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/**
 * Monitoring → Muammolar: bir xil F.I.Sh.li talabalar (faqat super admin, 2026-11-27).
 * Birlashtirish faqat qo'lda — ikki xil odamning ismi bir xil bo'lishi mumkin.
 */
export function DuplicateStudentsCard() {
  const { t } = useTranslation();
  const { data, isPending, error } = useStudentDuplicates(true);
  const [merging, setMerging] = useState<DuplicateGroup | null>(null);

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base font-bold">
          <Copy className="h-5 w-5 text-amber-500" />
          {t("duplicateStudents.title")}
          {data && data.length > 0 && (
            <Badge variant="destructive" className="text-[10px]">
              {data.length}
            </Badge>
          )}
        </CardTitle>
        <CardDescription className="text-xs">{t("duplicateStudents.description")}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {isPending && (
          <div className="flex h-16 items-center justify-center">
            <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
          </div>
        )}
        {error && (
          <Alert variant="destructive">
            <AlertDescription>
              {describeRequestError(error, t, "duplicateStudents.loadFailed")}
            </AlertDescription>
          </Alert>
        )}
        {data && data.length === 0 && (
          <EmptyState
            icon={CheckCircle2}
            title={t("duplicateStudents.emptyTitle")}
            description={t("duplicateStudents.emptyDescription")}
            compact
          />
        )}
        {data?.map((g) => (
          <div key={g.key} className="space-y-3 rounded-lg border border-border p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-sm font-semibold">
                {g.students[0]?.full_name}{" "}
                <span className="font-normal text-muted-foreground">
                  · {t("duplicateStudents.profiles", { n: g.students.length })}
                </span>
              </span>
              <Button
                size="sm"
                variant="secondary"
                className="gap-1.5"
                onClick={() => setMerging(g)}
              >
                <GitMerge className="h-4 w-4" />
                {t("duplicateStudents.mergeAction")}
              </Button>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              {g.students.map((s) => (
                <div key={s.id} className="rounded-md bg-muted/30 p-2.5">
                  <StudentMini s={s} />
                </div>
              ))}
            </div>
          </div>
        ))}
      </CardContent>
      {merging && <MergeDialog group={merging} onClose={() => setMerging(null)} />}
    </Card>
  );
}
