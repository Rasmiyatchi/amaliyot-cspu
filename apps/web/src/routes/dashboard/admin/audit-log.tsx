import { Download, History, Loader2, Lock, Search, Shield } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { ActionBadge, AuditDetail, RowSummary } from "@/components/admin/audit/audit-entry";
import {
  ACTION_LABEL_KEY,
  ENTITY_LABEL_KEY,
  actionLabel,
  entityLabel,
  roleLabel,
} from "@/components/admin/audit/audit-labels";
import { ListPagination } from "@/components/admin/students/list-pagination";
import { formatTashkentDateTime } from "@/components/attendance/attendance-date-utils";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { TableSkeleton } from "@/components/ui/loading-skeletons";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useDebounce } from "@/hooks/use-debounce";
import { dateLocale } from "@/i18n";
import { useAllFaculties } from "@/lib/api/academic";
import {
  downloadAuditLogsXlsx,
  useAuditActions,
  useAuditLogs,
  type AuditLog,
  type AuditLogFilters,
} from "@/lib/api/audit-logs";
import type { ISODate, UUID } from "@/lib/api/types";
import { useAuthStore } from "@/stores/auth";

const ALL = "__all__";
const PAGE_SIZE = 30;

const byLabel = (label: (v: string) => string) => (a: string, b: string) =>
  label(a).localeCompare(label(b), dateLocale());

export function AuditLogPage() {
  const { t } = useTranslation();
  const faculties = useAllFaculties();
  const actions = useAuditActions();
  const [action, setAction] = useState<string>(ALL);
  const [entity, setEntity] = useState<string>(ALL);
  const [facultyId, setFacultyId] = useState<string>(ALL);
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [searchInput, setSearchInput] = useState("");
  const search = useDebounce(searchInput.trim(), 300);
  // Kirishlar juda ko'p (har kuni minglab) — ikkalasi ham standart holda yashiriladi
  const [hideLogins, setHideLogins] = useState(true);
  const [hideFailedLogins, setHideFailedLogins] = useState(true);
  const isRoot = useAuthStore((s) => s.user?.is_root ?? false);
  const [showHidden, setShowHidden] = useState(false);
  const [page, setPage] = useState(1);
  const [opened, setOpened] = useState<AuditLog | null>(null);
  const [exporting, setExporting] = useState(false);

  const rangeInvalid = !!dateFrom && !!dateTo && dateTo < dateFrom;
  const excluded = [
    ...(hideLogins ? ["login"] : []),
    ...(hideFailedLogins ? ["login_failed"] : []),
  ];
  const filters: AuditLogFilters = {
    ...(action !== ALL ? { action } : {}),
    ...(entity !== ALL ? { entity_type: entity } : {}),
    ...(facultyId !== ALL ? { faculty_id: facultyId as UUID } : {}),
    ...(dateFrom && !rangeInvalid ? { date_from: dateFrom as ISODate } : {}),
    ...(dateTo && !rangeInvalid ? { date_to: dateTo as ISODate } : {}),
    ...(search ? { search } : {}),
    // Aniq amal tanlansa yashirish qo'llanmaydi (masalan, "Kirish" ni ko'rish uchun)
    ...(excluded.length > 0 && action === ALL ? { exclude_action: excluded } : {}),
    // Faqat ROOT yashirilgan yozuvlarni ham ko'ra oladi
    ...(isRoot && showHidden ? { show_hidden: true } : {}),
  };
  const { data, isPending, error, isFetching } = useAuditLogs(filters, page, PAGE_SIZE);

  const update = (fn: () => void) => {
    fn();
    setPage(1);
  };

  // Faqat jurnalda haqiqatan uchragan amallar (yuklanguncha — ma'lum ro'yxat); tanlangani doim qoladi
  const actionOptions = Array.from(
    new Set([
      ...(actions.data ?? Object.keys(ACTION_LABEL_KEY)),
      ...(action !== ALL ? [action] : []),
    ]),
  ).sort(byLabel(actionLabel));
  const entityOptions = Object.keys(ENTITY_LABEL_KEY).sort(byLabel(entityLabel));

  const handleExport = async () => {
    setExporting(true);
    try {
      await downloadAuditLogsXlsx(filters);
      toast.success(t("adminAuditLog.exported"));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("common.error"));
    } finally {
      setExporting(false);
    }
  };

  const hasFilters =
    action !== ALL ||
    entity !== ALL ||
    facultyId !== ALL ||
    !!dateFrom ||
    !!dateTo ||
    !!searchInput;

  return (
    <div className="container max-w-7xl py-4 sm:py-8">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3 sm:mb-6">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-primary/10">
            <Shield className="h-5 w-5 text-primary" />
          </div>
          <div>
            <h1 className="text-xl font-semibold sm:text-2xl">{t("adminAuditLog.title")}</h1>
            <p className="text-sm text-muted-foreground">{t("adminAuditLog.subtitle")}</p>
          </div>
        </div>
        <Button variant="outline" onClick={() => void handleExport()} disabled={exporting}>
          {exporting ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Download className="h-4 w-4" />
          )}
          {t("adminAuditLog.exportExcel")}
        </Button>
      </div>

      <Alert className="mb-4 py-2.5">
        <Lock className="h-4 w-4" />
        <AlertDescription className="space-y-0.5 text-xs">
          <p>{t("adminAuditLog.immutableNote")}</p>
          <p>{t("adminAuditLog.retentionNote")}</p>
        </AlertDescription>
      </Alert>

      <div className="mb-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        <div className="relative sm:col-span-2 lg:col-span-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            type="search"
            value={searchInput}
            onChange={(e) => update(() => setSearchInput(e.target.value))}
            placeholder={t("adminAuditLog.searchPlaceholder")}
            aria-label={t("adminAuditLog.searchPlaceholder")}
            className="pl-9"
          />
        </div>
        <Select value={action} onValueChange={(v) => update(() => setAction(v))}>
          <SelectTrigger aria-label={t("adminAuditLog.actionFilter")}>
            <SelectValue placeholder={t("adminAuditLog.actionFilter")} />
          </SelectTrigger>
          <SelectContent className="max-h-[320px]">
            <SelectItem value={ALL}>{t("adminAuditLog.allActions")}</SelectItem>
            {actionOptions.map((a) => (
              <SelectItem key={a} value={a}>
                {actionLabel(a)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select value={entity} onValueChange={(v) => update(() => setEntity(v))}>
          <SelectTrigger aria-label={t("adminAuditLog.entityFilter")}>
            <SelectValue placeholder={t("adminAuditLog.entityFilter")} />
          </SelectTrigger>
          <SelectContent className="max-h-[320px]">
            <SelectItem value={ALL}>{t("adminAuditLog.allEntities")}</SelectItem>
            {entityOptions.map((e) => (
              <SelectItem key={e} value={e}>
                {entityLabel(e)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select value={facultyId} onValueChange={(v) => update(() => setFacultyId(v))}>
          <SelectTrigger aria-label={t("common.faculty")}>
            <SelectValue placeholder={t("common.faculty")} />
          </SelectTrigger>
          <SelectContent className="max-h-[320px]">
            <SelectItem value={ALL}>{t("devicesPage.allFaculties")}</SelectItem>
            {(faculties.data ?? []).map((f) => (
              <SelectItem key={f.id} value={f.id}>
                {f.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <div className="flex items-center gap-2">
          <Label htmlFor="al-from" className="w-10 shrink-0 text-xs text-muted-foreground">
            {t("adminAuditLog.from")}
          </Label>
          <Input
            id="al-from"
            type="date"
            value={dateFrom}
            onChange={(e) => update(() => setDateFrom(e.target.value))}
          />
        </div>
        <div className="flex items-center gap-2">
          <Label htmlFor="al-to" className="w-10 shrink-0 text-xs text-muted-foreground">
            {t("adminAuditLog.to")}
          </Label>
          <Input
            id="al-to"
            type="date"
            value={dateTo}
            min={dateFrom || undefined}
            onChange={(e) => update(() => setDateTo(e.target.value))}
          />
        </div>
        <label className="flex cursor-pointer items-center gap-2 text-sm">
          <input
            type="checkbox"
            className="h-4 w-4 accent-primary"
            checked={hideLogins}
            onChange={(e) => update(() => setHideLogins(e.target.checked))}
          />
          {t("adminAuditLog.hideLogins")}
        </label>
        <label className="flex cursor-pointer items-center gap-2 text-sm">
          <input
            type="checkbox"
            className="h-4 w-4 accent-primary"
            checked={hideFailedLogins}
            onChange={(e) => update(() => setHideFailedLogins(e.target.checked))}
          />
          {t("adminAuditLog.hideFailedLogins")}
        </label>
        {isRoot && (
          <label className="flex cursor-pointer items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="h-4 w-4 accent-primary"
              checked={showHidden}
              onChange={(e) => update(() => setShowHidden(e.target.checked))}
            />
            {t("adminAuditLog.showHidden")}
          </label>
        )}
        {hasFilters && (
          <Button
            variant="ghost"
            className="justify-self-start"
            onClick={() =>
              update(() => {
                setAction(ALL);
                setEntity(ALL);
                setFacultyId(ALL);
                setDateFrom("");
                setDateTo("");
                setSearchInput("");
              })
            }
          >
            {t("common.clear")}
          </Button>
        )}
      </div>
      {rangeInvalid && (
        <p className="mb-3 text-xs text-destructive">{t("bulkEdit.datesInvalid")}</p>
      )}

      {isPending && <TableSkeleton rows={10} columns={5} />}
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error.message}</AlertDescription>
        </Alert>
      )}

      {data && data.items.length === 0 && (
        <EmptyState
          icon={History}
          title={t("adminAuditLog.emptyTitle")}
          description={t("adminAuditLog.emptyDescription")}
          accent="muted"
        />
      )}

      {data && data.items.length > 0 && (
        <div className="space-y-3">
          {/* Telefon: kartalar */}
          <ul className="space-y-2 md:hidden">
            {data.items.map((log) => (
              <li key={log.id}>
                <button
                  type="button"
                  onClick={() => setOpened(log)}
                  className="w-full space-y-1.5 rounded-lg border border-border p-3 text-left text-sm transition-colors hover:bg-muted/40"
                >
                  <div className="flex items-center justify-between gap-2">
                    <ActionBadge action={log.action} />
                    <span className="text-xs text-muted-foreground">
                      {formatTashkentDateTime(log.created_at, dateLocale())}
                    </span>
                  </div>
                  <div className="text-xs text-muted-foreground">
                    {log.actor_name ?? "—"}
                    {" · "}
                    {entityLabel(log.entity_type)}
                  </div>
                  <RowSummary log={log} />
                </button>
              </li>
            ))}
          </ul>

          {/* Kompyuter: jadval */}
          <div className="hidden rounded-lg border border-border md:block">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="w-[150px]">{t("adminAuditLog.timeColumn")}</TableHead>
                  <TableHead className="w-[170px]">{t("adminAuditLog.whoColumn")}</TableHead>
                  <TableHead className="w-[140px]">{t("adminAuditLog.actionColumn")}</TableHead>
                  <TableHead className="w-[140px]">{t("adminAuditLog.entityColumn")}</TableHead>
                  <TableHead>{t("adminAuditLog.detailColumn")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.items.map((log) => (
                  <TableRow
                    key={log.id}
                    className="cursor-pointer align-top"
                    onClick={() => setOpened(log)}
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        setOpened(log);
                      }
                    }}
                  >
                    <TableCell className="font-mono text-xs text-muted-foreground">
                      {formatTashkentDateTime(log.created_at, dateLocale())}
                    </TableCell>
                    <TableCell>
                      <div className="text-sm">{log.actor_name ?? "—"}</div>
                      {log.actor_role && (
                        <div className="text-xs text-muted-foreground">
                          {roleLabel(log.actor_role)}
                        </div>
                      )}
                    </TableCell>
                    <TableCell>
                      <ActionBadge action={log.action} />
                    </TableCell>
                    <TableCell className="text-sm">{entityLabel(log.entity_type)}</TableCell>
                    <TableCell className="text-sm">
                      <RowSummary log={log} />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>

          <ListPagination
            page={page}
            pageSize={PAGE_SIZE}
            total={data.total}
            onPageChange={setPage}
            disabled={isFetching}
          />
        </div>
      )}

      {opened && <AuditDetail log={opened} isRoot={isRoot} onClose={() => setOpened(null)} />}
    </div>
  );
}
