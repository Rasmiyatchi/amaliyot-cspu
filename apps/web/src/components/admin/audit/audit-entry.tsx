import { ArrowRight, Eye, EyeOff } from "lucide-react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import {
  ACTION_VARIANT,
  actionLabel,
  affectedOf,
  bulkItemsOf,
  entityLabel,
  extractChanges,
  isChange,
  roleLabel,
} from "@/components/admin/audit/audit-labels";
import { fieldLabel, formatChangeValue } from "@/components/admin/audit/change-format";
import { formatTashkentDateTime } from "@/components/attendance/attendance-date-utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { dateLocale } from "@/i18n";
import {
  useHideAuditLog,
  useUnhideAuditLog,
  type AuditChange,
  type AuditLog,
} from "@/lib/api/audit-logs";

export function ChangeLine({
  c,
}: {
  c: AuditChange & { before_label?: string | null; after_label?: string | null };
}) {
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-xs">
      <span className="font-medium">{fieldLabel(c.field)}:</span>
      <span className="text-muted-foreground line-through decoration-destructive/60">
        {formatChangeValue(c.field, c.before, c.before_label)}
      </span>
      <ArrowRight className="h-3 w-3 text-muted-foreground" />
      <span>{formatChangeValue(c.field, c.after, c.after_label)}</span>
    </div>
  );
}

export function ActionBadge({ action }: { action: string }) {
  useTranslation();
  return (
    <Badge variant={ACTION_VARIANT[action] ?? "outline"} className="whitespace-nowrap">
      {actionLabel(action)}
    </Badge>
  );
}

/** Yozuv tafsiloti: kim, nima, eski → yangi qiymatlar, elementlar va xom JSON. */
export function AuditDetail({
  log,
  isRoot,
  onClose,
}: {
  log: AuditLog;
  isRoot: boolean;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const hide = useHideAuditLog();
  const unhide = useUnhideAuditLog();
  const meta = log.metadata_json;
  const changes = extractChanges(meta);
  const { n, result } = affectedOf(meta);
  const items = bulkItemsOf(meta);
  const subjects = log.subject_student_ids?.length ?? 0;

  const toggleHidden = async () => {
    try {
      if (log.is_hidden) {
        await unhide.mutateAsync(log.id);
        toast.success(t("adminAuditLog.unhidden"));
      } else {
        await hide.mutateAsync(log.id);
        toast.success(t("adminAuditLog.hidden"));
      }
      onClose();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("common.error"));
    }
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle className="flex flex-wrap items-center gap-2 pr-6">
            <ActionBadge action={log.action} />
            {log.is_hidden && (
              <Badge variant="outline" className="text-muted-foreground">
                {t("adminAuditLog.hiddenBadge")}
              </Badge>
            )}
            <span className="break-words text-base">{log.summary}</span>
          </DialogTitle>
          <DialogDescription>
            {formatTashkentDateTime(log.created_at, dateLocale())}
          </DialogDescription>
        </DialogHeader>

        {isRoot && (
          <Button
            variant="outline"
            size="sm"
            className="self-start"
            onClick={() => void toggleHidden()}
            disabled={hide.isPending || unhide.isPending}
          >
            {log.is_hidden ? <Eye className="h-4 w-4" /> : <EyeOff className="h-4 w-4" />}
            {log.is_hidden ? t("adminAuditLog.unhide") : t("adminAuditLog.hide")}
          </Button>
        )}
        <dl className="grid grid-cols-[minmax(0,8rem)_minmax(0,1fr)] gap-x-3 gap-y-1.5 rounded-lg border border-border bg-muted/20 p-3 text-xs">
          <dt className="text-muted-foreground">{t("adminAuditLog.whoColumn")}</dt>
          <dd>
            {log.actor_name ?? "—"}
            {log.actor_role && (
              <span className="text-muted-foreground">
                {" · "}
                {roleLabel(log.actor_role)}
              </span>
            )}
          </dd>
          <dt className="text-muted-foreground">{t("adminAuditLog.entityColumn")}</dt>
          <dd className="break-all">
            {entityLabel(log.entity_type)}
            {log.entity_id && (
              <span className="font-mono text-muted-foreground"> · {log.entity_id}</span>
            )}
          </dd>
          {subjects > 0 && (
            <>
              <dt className="text-muted-foreground">{t("adminAuditLog.subjects")}</dt>
              <dd>{t("adminAuditLog.subjectsN", { n: subjects })}</dd>
            </>
          )}
          {n !== null && (
            <>
              <dt className="text-muted-foreground">{t("adminAuditLog.affected")}</dt>
              <dd>
                {n}
                {result && (
                  <span className="text-muted-foreground">
                    {" "}
                    · {t(`adminAuditLog.result.${result}`, { defaultValue: result })}
                  </span>
                )}
              </dd>
            </>
          )}
          <dt className="text-muted-foreground">IP</dt>
          <dd className="font-mono">{log.ip ?? "—"}</dd>
          <dt className="text-muted-foreground">{t("adminAuditLog.userAgent")}</dt>
          <dd className="break-all">{log.user_agent ?? "—"}</dd>
        </dl>

        {changes.length > 0 && (
          <section className="space-y-1.5">
            <h3 className="text-sm font-semibold">{t("adminAuditLog.changesTitle")}</h3>
            <div className="space-y-1 rounded-lg border border-border p-3">
              {changes.map((c) => (
                <ChangeLine key={c.field} c={c} />
              ))}
            </div>
          </section>
        )}

        {items.length > 0 && (
          <section className="space-y-1.5">
            <h3 className="text-sm font-semibold">
              {t("adminAuditLog.itemsTitle", { n: items.length })}
            </h3>
            <ul className="max-h-64 divide-y divide-border overflow-y-auto rounded-lg border border-border text-xs">
              {items.map((it, i) => (
                <li key={i} className="space-y-0.5 px-3 py-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium">{it.student ?? "—"}</span>
                    {it.ok === false && (
                      <Badge variant="destructive">{t("adminAuditLog.itemFailed")}</Badge>
                    )}
                  </div>
                  {it.error && <div className="text-destructive">{it.error}</div>}
                  {(it.changes ?? []).filter(isChange).map((c) => (
                    <ChangeLine key={c.field} c={c} />
                  ))}
                </li>
              ))}
            </ul>
          </section>
        )}

        {meta && (
          <details className="rounded-lg border border-border p-3 text-xs">
            <summary className="cursor-pointer text-muted-foreground">
              {t("adminAuditLog.rawData")}
            </summary>
            <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all">
              {JSON.stringify(meta, null, 2)}
            </pre>
          </details>
        )}
      </DialogContent>
    </Dialog>
  );
}

/** Ro'yxatdagi qisqa tafsilot: matn, 2 tagacha o'zgarish va ta'sir soni. */
export function RowSummary({ log }: { log: AuditLog }) {
  const { t } = useTranslation();
  const changes = extractChanges(log.metadata_json);
  const { n } = affectedOf(log.metadata_json);
  return (
    <div className="min-w-0 space-y-1">
      <div className="break-words">
        {log.is_hidden && (
          <Badge variant="outline" className="mr-1.5 align-middle text-muted-foreground">
            {t("adminAuditLog.hiddenBadge")}
          </Badge>
        )}
        {log.summary}
      </div>
      {changes.slice(0, 2).map((c) => (
        <ChangeLine key={c.field} c={c} />
      ))}
      {changes.length > 2 && (
        <div className="text-xs text-muted-foreground">
          {t("adminAuditLog.moreChanges", { n: changes.length - 2 })}
        </div>
      )}
      {n !== null && (
        <Badge variant="outline" className="font-normal">
          {t("adminAuditLog.affectedN", { n })}
        </Badge>
      )}
    </div>
  );
}
