import { ChevronLeft, ChevronRight, Loader2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { TaskStatusBadge } from "@/components/admin/tasks/task-status-badge";
import { formatTashkentDate } from "@/components/attendance/attendance-date-utils";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { dateLocale } from "@/i18n";
import { useMonitoringTaskItems, type TaskItemKey } from "@/lib/api/monitoring";
import type { UUID } from "@/lib/api/types";
import type { MonitoringFilters } from "@/lib/monitoring-filters";

const PAGE_SIZE = 20;

export type TaskItemsTarget = {
  title: string;
  status: TaskItemKey;
  templateId?: UUID;
  /** Fakultetlar jadvalidan — shu fakultet bilan (fakultet admini uchun server baribir o'zinikini oladi) */
  faculty?: UUID;
};

/** Karta/voronka/shablon ortidagi topshiriqlar ro'yxati — faqat ko'rish. */
export function TaskItemsDialog({
  target,
  filters,
  pendingHref,
  onClose,
}: {
  target: TaskItemsTarget | null;
  filters: MonitoringFilters;
  /** «Tekshiruvda» uchun — baholash sahifasiga havola (ruxsat bo'lsa) */
  pendingHref?: string;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const locale = dateLocale();
  // Sahifa — har yangi ro'yxat uchun 1 dan (effektsiz: holat ro'yxatga bog'langan)
  const [paging, setPaging] = useState<{ target: TaskItemsTarget | null; page: number }>({
    target,
    page: 1,
  });
  const page = paging.target === target ? paging.page : 1;
  const setPage = (next: number) => setPaging({ target, page: next });

  const scoped: MonitoringFilters = target?.faculty
    ? { ...filters, faculty: target.faculty }
    : filters;
  const { data, isPending, isFetching, error } = useMonitoringTaskItems(
    scoped,
    target
      ? { status: target.status, templateId: target.templateId, page, pageSize: PAGE_SIZE }
      : null,
  );
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <Dialog open={!!target} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-h-[90vh] max-w-5xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{target?.title}</DialogTitle>
          <DialogDescription>
            {data ? t("monitoringCenter.items.total", { count: data.total }) : "\u00a0"}
          </DialogDescription>
        </DialogHeader>

        {target?.status === "submitted" && pendingHref && (
          <Button asChild variant="outline" size="sm" className="w-fit text-xs">
            <Link to={pendingHref}>{t("monitoringCenter.items.openPending")}</Link>
          </Button>
        )}

        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error.message}</AlertDescription>
          </Alert>
        )}
        {isPending && !error && (
          <div className="flex justify-center py-10">
            <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
          </div>
        )}

        {data && (
          <>
            {data.items.length === 0 ? (
              <p className="py-8 text-center text-sm text-muted-foreground">
                {t("monitoringCenter.items.empty")}
              </p>
            ) : (
              <div className="overflow-x-auto rounded-md border border-border">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{t("monitoringCenter.items.student")}</TableHead>
                      <TableHead>{t("monitoringCenter.items.task")}</TableHead>
                      <TableHead>{t("monitoringCenter.items.status")}</TableHead>
                      <TableHead className="whitespace-nowrap">
                        {t("monitoringCenter.items.due")}
                      </TableHead>
                      <TableHead className="whitespace-nowrap">
                        {t("monitoringCenter.items.submitted")}
                      </TableHead>
                      <TableHead>{t("monitoringCenter.items.supervisor")}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {data.items.map((it) => (
                      <TableRow key={it.task_id}>
                        <TableCell className="text-xs">
                          <div className="font-medium text-foreground">{it.student_full_name}</div>
                          <div className="text-muted-foreground">
                            {[it.group_name, it.faculty_name].filter(Boolean).join(" · ") || "—"}
                          </div>
                        </TableCell>
                        <TableCell className="max-w-[260px] text-xs">{it.template_title}</TableCell>
                        <TableCell className="text-xs">
                          <div className="flex flex-wrap items-center gap-1">
                            <TaskStatusBadge status={it.status} />
                            {it.overdue && (
                              <Badge variant="destructive" className="text-[10px]">
                                {t("monitoringCenter.tasks.cards.overdue")}
                              </Badge>
                            )}
                          </div>
                        </TableCell>
                        <TableCell className="whitespace-nowrap text-xs tabular-nums">
                          {formatTashkentDate(it.due_date, locale)}
                        </TableCell>
                        <TableCell className="whitespace-nowrap text-xs tabular-nums">
                          {formatTashkentDate(it.submitted_at, locale)}
                        </TableCell>
                        <TableCell className="text-xs">{it.supervisor_full_name ?? "—"}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
            {pages > 1 && (
              <div className="flex items-center justify-end gap-2 text-xs text-muted-foreground">
                {isFetching && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                <span>{t("monitoringCenter.items.page", { page, pages })}</span>
                <Button
                  variant="outline"
                  size="icon"
                  className="h-8 w-8"
                  disabled={page <= 1}
                  onClick={() => setPage(page - 1)}
                  aria-label={t("monitoringCenter.items.prev")}
                >
                  <ChevronLeft className="h-4 w-4" />
                </Button>
                <Button
                  variant="outline"
                  size="icon"
                  className="h-8 w-8"
                  disabled={page >= pages}
                  onClick={() => setPage(page + 1)}
                  aria-label={t("monitoringCenter.items.next")}
                >
                  <ChevronRight className="h-4 w-4" />
                </Button>
              </div>
            )}
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
