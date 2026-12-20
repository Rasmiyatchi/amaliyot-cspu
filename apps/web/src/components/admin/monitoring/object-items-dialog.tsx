import { ChevronLeft, ChevronRight, ExternalLink, Loader2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { percentTone } from "@/components/admin/monitoring/percent-tone";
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
import {
  useMonitoringObjectItems,
  type MonitoringObjectRow,
  type ObjectItemKey,
} from "@/lib/api/monitoring";
import type { OrganizationKind } from "@/lib/api/types";
import { objectsCatalogHref, type MonitoringFilters } from "@/lib/monitoring-filters";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 20;

export type ObjectItemsTarget = {
  title: string;
  key: ObjectItemKey;
  kind?: OrganizationKind;
  /** Hudud jadvalidagi aniq qiymat; ko'rsatilmagan — `NOT_SPECIFIED` */
  region?: string;
  district?: string;
};

/** Karta, bandlik guruhi, sifat bandi yoki hudud/tur ortidagi tashkilotlar — faqat ko'rish. */
export function ObjectItemsDialog({
  target,
  filters,
  largeRadius,
  canCatalog,
  onClose,
}: {
  target: ObjectItemsTarget | null;
  filters: MonitoringFilters;
  largeRadius: number;
  /** Katalogga havola (`partners` ruxsati) */
  canCatalog: boolean;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  // Sahifa — har yangi ro'yxat uchun 1 dan (effektsiz: holat ro'yxatga bog'langan)
  const [paging, setPaging] = useState<{ target: ObjectItemsTarget | null; page: number }>({
    target,
    page: 1,
  });
  const page = paging.target === target ? paging.page : 1;
  const setPage = (next: number) => setPaging({ target, page: next });

  const { data, isPending, isFetching, error } = useMonitoringObjectItems(
    filters,
    target
      ? {
          key: target.key,
          kind: target.kind,
          region: target.region,
          district: target.district,
          page,
          pageSize: PAGE_SIZE,
        }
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
                      <TableHead>{t("monitoringCenter.objects.items.organization")}</TableHead>
                      <TableHead className="whitespace-nowrap text-right">
                        {t("monitoringCenter.objects.items.students")}
                      </TableHead>
                      <TableHead className="text-right">
                        {t("monitoringCenter.objects.items.attendance")}
                      </TableHead>
                      <TableHead>{t("monitoringCenter.objects.items.issues")}</TableHead>
                      {canCatalog && (
                        <TableHead className="w-10">
                          <span className="sr-only">
                            {t("monitoringCenter.objects.items.openCatalog")}
                          </span>
                        </TableHead>
                      )}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {data.items.map((row) => (
                      <ObjectRow
                        key={row.organization_id}
                        row={row}
                        largeRadius={largeRadius}
                        canCatalog={canCatalog}
                      />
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

function ObjectRow({
  row,
  largeRadius,
  canCatalog,
}: {
  row: MonitoringObjectRow;
  largeRadius: number;
  canCatalog: boolean;
}) {
  const { t } = useTranslation();
  const place = [row.region, row.district].filter(Boolean).join(" · ");
  const over = row.occupancy === "full";
  return (
    <TableRow>
      <TableCell className="min-w-[220px] text-xs">
        <div className="font-medium text-foreground">{row.name}</div>
        <div className="text-muted-foreground">
          {t(`objectsOrganizationsList.kindsShort.${row.kind}`)}
          {place ? ` · ${place}` : ""}
        </div>
      </TableCell>
      <TableCell className="whitespace-nowrap text-right text-xs tabular-nums">
        <span className={cn(over && "font-semibold text-destructive")}>{row.students}</span>
        <span className="text-muted-foreground"> / {row.capacity ?? "—"}</span>
        {row.occupancy_percent !== null && (
          <div className="text-[11px] text-muted-foreground">{row.occupancy_percent}%</div>
        )}
      </TableCell>
      <TableCell
        className={cn("text-right text-xs tabular-nums", percentTone(row.attendance_percent))}
      >
        {row.attendance_percent !== null ? `${row.attendance_percent}%` : "—"}
      </TableCell>
      <TableCell className="text-xs">
        {row.issues.length === 0 ? (
          <span className="text-muted-foreground">—</span>
        ) : (
          <div className="flex flex-wrap gap-1">
            {row.issues.map((issue) => (
              <Badge
                key={issue}
                variant="outline"
                className={cn(
                  "text-[10px] font-medium",
                  issue === "no_geo"
                    ? "border-destructive/30 bg-destructive/10 text-destructive"
                    : "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-400",
                )}
              >
                {issue === "large_radius"
                  ? t("monitoringCenter.objects.items.issue.large_radius", {
                      m: row.geo_radius_m ?? largeRadius,
                    })
                  : issue === "incomplete_requisites"
                    ? t("monitoringCenter.objects.items.issue.incomplete_requisites", {
                        list: row.missing_requisites
                          .map((f) => t(`monitoringCenter.objects.requisites.${f}`))
                          .join(", "),
                      })
                    : t(`monitoringCenter.objects.items.issue.${issue}`)}
              </Badge>
            ))}
          </div>
        )}
      </TableCell>
      {canCatalog && (
        <TableCell>
          <Button
            asChild
            variant="ghost"
            size="icon"
            className="h-8 w-8"
            title={t("monitoringCenter.objects.items.openCatalog")}
          >
            <Link
              to={objectsCatalogHref({ search: row.name })}
              aria-label={t("monitoringCenter.objects.items.openCatalog")}
            >
              <ExternalLink className="h-3.5 w-3.5" />
            </Link>
          </Button>
        </TableCell>
      )}
    </TableRow>
  );
}
