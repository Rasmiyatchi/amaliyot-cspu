import { AlertTriangle, Ban, Download, Loader2, Search, Settings } from "lucide-react";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { toast } from "sonner";

import { matchesSearch } from "@/components/admin/assignments/search-select-utils";
import { percentTone } from "@/components/admin/monitoring/percent-tone";
import { formatTashkentDate } from "@/components/attendance/attendance-date-utils";
import { describeRequestError } from "@/components/attendance/request-error";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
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
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import { dateLocale } from "@/i18n";
import {
  downloadAttendanceWarningsExcel,
  useAttendanceWarnings,
  useConfirmAttendanceWarnings,
  type AttendanceWarning,
} from "@/lib/api/attendance-control";

/**
 * Davomat ogohlantirishlari (2026-11-26) — faqat Super Admin.
 * Faol amaliyotda bugungacha davomati chegaradan past talabalar. Kirish FAQAT shu yerda
 * tasdiqlangandan keyin cheklanadi (avtomatik emas); cheklov "Kirish cheklovlari" ro'yxatiga tushadi.
 */
export function AttendanceWarningsPanel() {
  const { t } = useTranslation();
  const locale = dateLocale();
  const { data, isPending, isFetching, error } = useAttendanceWarnings();
  const [q, setQ] = useState("");
  const [showRestricted, setShowRestricted] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(() => new Set());
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [downloading, setDownloading] = useState(false);

  // Excel: ro'yxatdagi barcha talabalar (cheklanganlari ham) — Telegram'da e'lon qilish uchun
  const downloadExcel = async () => {
    setDownloading(true);
    try {
      await downloadAttendanceWarningsExcel(t("attendanceControl.downloadError"));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("attendanceControl.downloadError"));
    } finally {
      setDownloading(false);
    }
  };

  const threshold = data?.threshold ?? 60;
  const items = useMemo(
    () =>
      (data?.items ?? []).filter(
        (w) =>
          (showRestricted || !w.restricted) &&
          matchesSearch(
            [w.student_full_name, w.student_hemis_id, w.group_name, w.faculty_name]
              .filter(Boolean)
              .join(" "),
            q,
          ),
      ),
    [data, q, showRestricted],
  );
  const selectable = items.filter((w) => !w.restricted);
  const allSelected =
    selectable.length > 0 && selectable.every((w) => selected.has(w.assignment_id));
  const chosen = (data?.items ?? []).filter((w) => selected.has(w.assignment_id) && !w.restricted);
  const restrictedCount = (data?.items ?? []).filter((w) => w.restricted).length;

  const toggle = (id: string) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  const toggleAll = () =>
    setSelected((prev) => {
      const next = new Set(prev);
      for (const w of selectable) {
        if (allSelected) next.delete(w.assignment_id);
        else next.add(w.assignment_id);
      }
      return next;
    });

  if (isPending) {
    return (
      <div className="flex justify-center py-10">
        <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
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
  if (data && !data.enabled) {
    return (
      <Alert>
        <Settings className="h-4 w-4" />
        <AlertDescription className="flex flex-wrap items-center gap-2">
          {t("attendanceControl.disabled")}
          <Button asChild size="sm" variant="outline">
            <Link to="/admin/system-settings">{t("attendanceControl.openSettings")}</Link>
          </Button>
        </AlertDescription>
      </Alert>
    );
  }

  return (
    <div className="space-y-3">
      <Alert>
        <AlertTriangle className="h-4 w-4" />
        <AlertDescription className="text-xs">
          {t("attendanceControl.explain", { n: threshold })}
        </AlertDescription>
      </Alert>

      <div className="flex flex-wrap items-center gap-2">
        <div className="relative w-full sm:w-72">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder={t("attendanceControl.searchPlaceholder")}
            aria-label={t("attendanceControl.searchPlaceholder")}
            className="pl-9"
          />
        </div>
        {restrictedCount > 0 && (
          <label className="flex cursor-pointer items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="h-4 w-4 accent-primary"
              checked={showRestricted}
              onChange={(e) => setShowRestricted(e.target.checked)}
            />
            {t("attendanceControl.showRestricted", { n: restrictedCount })}
          </label>
        )}
        <div className="ml-auto flex items-center gap-2">
          {isFetching && <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />}
          <Button
            variant="outline"
            disabled={downloading || (data?.items.length ?? 0) === 0}
            onClick={() => void downloadExcel()}
          >
            {downloading ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Download className="h-4 w-4" />
            )}
            {t("attendanceControl.downloadExcel")}
          </Button>
          <Button
            variant="destructive"
            disabled={chosen.length === 0}
            onClick={() => setConfirmOpen(true)}
          >
            <Ban className="h-4 w-4" />
            {t("attendanceControl.restrictSelected", { n: chosen.length })}
          </Button>
        </div>
      </div>

      {items.length === 0 ? (
        <EmptyState
          icon={AlertTriangle}
          title={t("attendanceControl.emptyTitle")}
          description={t("attendanceControl.emptyDescription", { n: threshold })}
          accent="success"
        />
      ) : (
        <Card className="overflow-hidden">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-10">
                  <input
                    type="checkbox"
                    className="h-4 w-4 accent-primary"
                    checked={allSelected}
                    onChange={toggleAll}
                    disabled={selectable.length === 0}
                    aria-label={t("attendanceControl.selectAll")}
                  />
                </TableHead>
                <TableHead>{t("common.student")}</TableHead>
                <TableHead className="hidden md:table-cell">{t("common.group")}</TableHead>
                <TableHead className="hidden lg:table-cell">{t("common.practiceType")}</TableHead>
                <TableHead className="text-right">{t("attendanceControl.percent")}</TableHead>
                <TableHead className="hidden text-right sm:table-cell">
                  {t("attendanceControl.days")}
                </TableHead>
                <TableHead>{t("attendanceControl.status")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {items.map((w) => (
                <TableRow key={w.assignment_id}>
                  <TableCell>
                    <input
                      type="checkbox"
                      className="h-4 w-4 accent-primary"
                      checked={selected.has(w.assignment_id)}
                      onChange={() => toggle(w.assignment_id)}
                      disabled={w.restricted}
                      aria-label={w.student_full_name}
                    />
                  </TableCell>
                  <TableCell>
                    <div className="font-medium">{w.student_full_name}</div>
                    <div className="font-mono text-xs text-muted-foreground">
                      {w.student_hemis_id ?? "—"}
                    </div>
                  </TableCell>
                  <TableCell className="hidden text-sm md:table-cell">
                    <div>{w.group_name ?? "—"}</div>
                    <div className="max-w-[200px] truncate text-xs text-muted-foreground">
                      {w.faculty_name ?? ""}
                    </div>
                  </TableCell>
                  <TableCell className="hidden text-sm lg:table-cell">
                    <div>{w.practice_type_name ?? "—"}</div>
                    <div className="text-xs text-muted-foreground">
                      {formatTashkentDate(w.start_date, locale)} —{" "}
                      {formatTashkentDate(w.end_date, locale)}
                    </div>
                  </TableCell>
                  <TableCell className={`text-right text-lg font-black ${percentTone(w.percent)}`}>
                    {w.percent}%
                  </TableCell>
                  <TableCell className="hidden text-right text-xs tabular-nums text-muted-foreground sm:table-cell">
                    {t("attendanceControl.daysValue", {
                      green: w.green_days,
                      expected: w.expected_days ?? "—",
                      red: w.red_count,
                    })}
                  </TableCell>
                  <TableCell>
                    {w.restricted ? (
                      <Badge variant="destructive">{t("attendanceControl.restricted")}</Badge>
                    ) : (
                      <Badge variant="outline">{t("attendanceControl.warning")}</Badge>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Card>
      )}

      <ConfirmRestrictDialog
        open={confirmOpen}
        items={chosen}
        threshold={threshold}
        onClose={() => setConfirmOpen(false)}
        onDone={() => {
          setConfirmOpen(false);
          setSelected(new Set());
        }}
      />
    </div>
  );
}

function ConfirmRestrictDialog({
  open,
  items,
  threshold,
  onClose,
  onDone,
}: {
  open: boolean;
  items: AttendanceWarning[];
  threshold: number;
  onClose: () => void;
  onDone: () => void;
}) {
  const { t } = useTranslation();
  const confirm = useConfirmAttendanceWarnings();
  const defaultMessage = t("attendanceControl.defaultMessage", { n: threshold });
  const [message, setMessage] = useState("");
  const [endsAt, setEndsAt] = useState("");
  const [touched, setTouched] = useState(false);
  const text = touched ? message : defaultMessage;

  const submit = async () => {
    try {
      const res = await confirm.mutateAsync({
        assignment_ids: items.map((w) => w.assignment_id),
        message: text.trim() || null,
        // datetime-local — Toshkent devor soati (server zonasiz qiymatni shunday oladi)
        ends_at: endsAt || null,
      });
      if (res.skipped.length === 0) {
        toast.success(t("attendanceControl.toastDone", { n: res.restricted.length }));
      } else {
        toast.warning(
          t("attendanceControl.toastPartial", {
            n: res.restricted.length,
            skipped: res.skipped.length,
          }),
        );
      }
      setTouched(false);
      setMessage("");
      setEndsAt("");
      onDone();
    } catch (e) {
      toast.error(describeRequestError(e, t));
    }
  };

  return (
    <Dialog open={open} onOpenChange={(o) => !o && !confirm.isPending && onClose()}>
      <DialogContent className="max-h-[92dvh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{t("attendanceControl.confirmTitle", { n: items.length })}</DialogTitle>
          <DialogDescription>{t("attendanceControl.confirmDescription")}</DialogDescription>
        </DialogHeader>
        <ul className="max-h-40 overflow-y-auto rounded-md border border-border text-sm">
          {items.map((w) => (
            <li
              key={w.assignment_id}
              className="flex justify-between gap-2 border-b border-border px-3 py-1.5 last:border-0"
            >
              <span className="truncate">{w.student_full_name}</span>
              <span className="shrink-0 font-semibold tabular-nums">{w.percent}%</span>
            </li>
          ))}
        </ul>
        <div className="space-y-1.5">
          <Label htmlFor="ac-message">{t("attendanceControl.messageLabel")}</Label>
          <Textarea
            id="ac-message"
            rows={3}
            maxLength={1000}
            value={text}
            onChange={(e) => {
              setTouched(true);
              setMessage(e.target.value);
            }}
          />
          <p className="text-xs text-muted-foreground">{t("attendanceControl.messageHint")}</p>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="ac-ends">{t("attendanceControl.endsAtLabel")}</Label>
          <Input
            id="ac-ends"
            type="datetime-local"
            value={endsAt}
            onChange={(e) => setEndsAt(e.target.value)}
          />
          <p className="text-xs text-muted-foreground">{t("attendanceControl.endsAtHint")}</p>
        </div>
        <DialogFooter className="gap-2">
          <Button variant="ghost" onClick={onClose} disabled={confirm.isPending}>
            {t("common.cancel")}
          </Button>
          <Button
            variant="destructive"
            onClick={() => void submit()}
            disabled={confirm.isPending || items.length === 0}
          >
            {confirm.isPending ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Ban className="h-4 w-4" />
            )}
            {t("attendanceControl.confirmButton", { n: items.length })}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
