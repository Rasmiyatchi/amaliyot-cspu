import { ChevronDown, History } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { ActionBadge, AuditDetail, RowSummary } from "@/components/admin/audit/audit-entry";
import { LOGIN_ACTIONS, roleLabel } from "@/components/admin/audit/audit-labels";
import { ListPagination } from "@/components/admin/students/list-pagination";
import { formatTashkentDateTime } from "@/components/attendance/attendance-date-utils";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { TableSkeleton } from "@/components/ui/loading-skeletons";
import { dateLocale } from "@/i18n";
import { useAuditLogs, type AuditLog, type AuditLogFilters } from "@/lib/api/audit-logs";
import type { UUID } from "@/lib/api/types";
import { useAuthStore } from "@/stores/auth";

const PAGE_SIZE = 15;

/**
 * Talaba tarixi (faqat Super Admin): shu talabaga tegishli barcha audit yozuvlari —
 * kim, qachon, nimani o'zgartirgani. Kirishlar standart holda yashiriladi.
 */
export function AuditHistoryPanel({ studentId }: { studentId: UUID }) {
  const { t } = useTranslation();
  const isRoot = useAuthStore((s) => s.user?.is_root ?? false);
  const [showLogins, setShowLogins] = useState(false);
  const [page, setPage] = useState(1);
  const [opened, setOpened] = useState<AuditLog | null>(null);

  const filters: AuditLogFilters = {
    student_id: studentId,
    ...(showLogins ? {} : { exclude_action: [...LOGIN_ACTIONS] }),
  };
  const { data, isPending, error, isFetching } = useAuditLogs(filters, page, PAGE_SIZE);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-muted-foreground">{t("adminAuditLog.history.hint")}</p>
        <label className="flex cursor-pointer items-center gap-2 text-sm">
          <input
            type="checkbox"
            className="h-4 w-4 accent-primary"
            checked={showLogins}
            onChange={(e) => {
              setShowLogins(e.target.checked);
              setPage(1);
            }}
          />
          {t("adminAuditLog.history.showLogins")}
        </label>
      </div>

      {isPending && <TableSkeleton rows={5} columns={3} />}
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error.message}</AlertDescription>
        </Alert>
      )}

      {data && data.items.length === 0 && (
        <EmptyState
          icon={History}
          title={t("adminAuditLog.history.emptyTitle")}
          description={t("adminAuditLog.history.emptyDescription")}
          accent="muted"
        />
      )}

      {data && data.items.length > 0 && (
        <>
          <ul className="space-y-2">
            {data.items.map((log) => (
              <li key={log.id}>
                <button
                  type="button"
                  onClick={() => setOpened(log)}
                  className="w-full space-y-1.5 rounded-lg border border-border p-3 text-left text-sm transition-colors hover:bg-muted/40"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <ActionBadge action={log.action} />
                    <span className="font-mono text-xs text-muted-foreground">
                      {formatTashkentDateTime(log.created_at, dateLocale())}
                    </span>
                  </div>
                  <div className="text-xs text-muted-foreground">
                    {log.actor_name ?? "—"}
                    {log.actor_role && ` · ${roleLabel(log.actor_role)}`}
                  </div>
                  <RowSummary log={log} />
                </button>
              </li>
            ))}
          </ul>
          <ListPagination
            page={page}
            pageSize={PAGE_SIZE}
            total={data.total}
            onPageChange={setPage}
            disabled={isFetching}
          />
        </>
      )}

      {opened && <AuditDetail log={opened} isRoot={isRoot} onClose={() => setOpened(null)} />}
    </div>
  );
}

/** Yig'iladigan "Tarix" bo'limi — ochilgandagina yuklanadi (talaba kartasi uchun). */
export function AuditHistorySection({ studentId }: { studentId: UUID }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <div className="min-w-0 space-y-2">
      <div className="flex items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
          <History className="h-3.5 w-3.5" />
          {t("adminAuditLog.history.title")}
        </h3>
        <Button size="sm" variant="ghost" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
          {open ? t("adminAuditLog.history.collapse") : t("adminAuditLog.history.expand")}
          <ChevronDown className={`h-4 w-4 transition-transform ${open ? "rotate-180" : ""}`} />
        </Button>
      </div>
      {open && <AuditHistoryPanel studentId={studentId} />}
    </div>
  );
}
