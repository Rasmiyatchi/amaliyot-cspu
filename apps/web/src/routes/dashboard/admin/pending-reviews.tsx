import { ArrowUpRight, ClipboardCheck, Search } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";

import { ListPagination } from "@/components/admin/students/list-pagination";
import { formatTashkentDateTime } from "@/components/attendance/attendance-date-utils";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { TableSkeleton } from "@/components/ui/loading-skeletons";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useDebounce } from "@/hooks/use-debounce";
import { dateLocale } from "@/i18n";
import { useAllFaculties } from "@/lib/api/academic";
import { pendingReviewLink, usePendingReviews, type PendingKind } from "@/lib/api/pending-reviews";
import type { UUID } from "@/lib/api/types";
import { useAuthStore } from "@/stores/auth";

const PAGE_SIZE = 20;
const ALL = "__all__";
const KINDS: PendingKind[] = ["tasks", "journals", "analyses"];

/**
 * Baholanmagan (tekshiruvni kutayotgan) ishlar — TZ 2026-10, 2-bo'lim.
 * Bosh sahifa/monitoringdagi son shu sahifaga olib keladi. Har qatordan topshiriqning
 * baholash oynasiga to'g'ridan-to'g'ri o'tiladi.
 */
export function PendingReviewsPage() {
  const { t } = useTranslation();
  const user = useAuthStore((s) => s.user);
  const facultyLocked = user?.role === "admin" && !!user.faculty_id;
  const faculties = useAllFaculties();
  const [searchParams] = useSearchParams();

  const initialKind = searchParams.get("kind");
  const [kind, setKind] = useState<PendingKind>(
    KINDS.includes(initialKind as PendingKind) ? (initialKind as PendingKind) : "tasks",
  );
  const [facultyId, setFacultyId] = useState<string>(ALL);
  const [searchInput, setSearchInput] = useState("");
  const search = useDebounce(searchInput.trim(), 300);
  const [page, setPage] = useState(1);

  const { data, isPending, error, isFetching } = usePendingReviews(
    {
      kind,
      ...(facultyId !== ALL ? { faculty_id: facultyId as UUID } : {}),
      ...(search ? { search } : {}),
    },
    page,
    PAGE_SIZE,
  );

  const changeKind = (k: PendingKind) => {
    setKind(k);
    setPage(1);
  };

  return (
    <div className="container max-w-6xl py-4 sm:py-8">
      <div className="mb-4 flex items-center gap-3 sm:mb-6">
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-primary/10">
          <ClipboardCheck className="h-5 w-5 text-primary" />
        </div>
        <div className="min-w-0">
          <h1 className="text-xl font-semibold sm:text-2xl">{t("pendingReviews.title")}</h1>
          <p className="text-sm text-muted-foreground">{t("pendingReviews.subtitle")}</p>
        </div>
      </div>

      <Tabs value={kind} onValueChange={(v) => changeKind(v as PendingKind)} className="mb-4">
        <TabsList className="h-auto flex-wrap">
          {KINDS.map((k) => (
            <TabsTrigger key={k} value={k}>
              {t(`pendingReviews.kinds.${k}`)}
              {kind === k && data ? ` (${data.total})` : ""}
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="relative w-full sm:w-72">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            type="search"
            value={searchInput}
            onChange={(e) => {
              setSearchInput(e.target.value);
              setPage(1);
            }}
            placeholder={t("pendingReviews.searchPlaceholder")}
            aria-label={t("pendingReviews.searchPlaceholder")}
            className="pl-9"
          />
        </div>
        {!facultyLocked && (
          <Select
            value={facultyId}
            onValueChange={(v) => {
              setFacultyId(v);
              setPage(1);
            }}
          >
            <SelectTrigger className="w-full sm:w-[240px]" aria-label={t("common.faculty")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent className="max-h-[300px]">
              <SelectItem value={ALL}>{t("pendingReviews.allFaculties")}</SelectItem>
              {(faculties.data ?? []).map((f) => (
                <SelectItem key={f.id} value={f.id}>
                  {f.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
      </div>

      {isPending && <TableSkeleton rows={8} columns={5} />}
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error.message}</AlertDescription>
        </Alert>
      )}
      {data && data.items.length === 0 && (
        <EmptyState
          icon={ClipboardCheck}
          title={t("pendingReviews.emptyTitle")}
          description={t("pendingReviews.emptyDescription")}
          accent="success"
        />
      )}

      {data && data.items.length > 0 && (
        <div className="space-y-3">
          <div className="rounded-lg border border-border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("common.student")}</TableHead>
                  <TableHead className="hidden md:table-cell">{t("common.group")}</TableHead>
                  <TableHead className="hidden lg:table-cell">{t("common.faculty")}</TableHead>
                  <TableHead>{t("pendingReviews.workColumn")}</TableHead>
                  <TableHead className="hidden sm:table-cell">{t("common.supervisor")}</TableHead>
                  <TableHead className="hidden sm:table-cell">
                    {t("pendingReviews.submittedColumn")}
                  </TableHead>
                  <TableHead className="w-[56px]" />
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.items.map((row) => (
                  <TableRow key={`${row.kind}-${row.id}`}>
                    <TableCell>
                      <Link
                        to={pendingReviewLink(row)}
                        className="font-medium hover:text-primary hover:underline"
                      >
                        {row.student_full_name}
                      </Link>
                      <div className="font-mono text-xs text-muted-foreground">
                        {row.student_hemis_id}
                      </div>
                    </TableCell>
                    <TableCell className="hidden text-sm md:table-cell">
                      {row.group_name ?? "—"}
                    </TableCell>
                    <TableCell className="hidden max-w-[200px] truncate text-sm lg:table-cell">
                      {row.faculty_name ?? "—"}
                    </TableCell>
                    <TableCell className="text-sm">
                      <div className="line-clamp-2 break-words">{row.title}</div>
                      <div className="text-xs text-muted-foreground">{row.practice_type_name}</div>
                    </TableCell>
                    <TableCell className="hidden text-sm sm:table-cell">
                      {row.supervisor_full_name?.trim() || "—"}
                    </TableCell>
                    <TableCell className="hidden text-xs text-muted-foreground sm:table-cell">
                      {row.submitted_at
                        ? formatTashkentDateTime(row.submitted_at, dateLocale())
                        : "—"}
                    </TableCell>
                    <TableCell>
                      <Button
                        asChild
                        size="icon"
                        variant="ghost"
                        className="h-8 w-8"
                        aria-label={t("pendingReviews.open")}
                        title={t("pendingReviews.open")}
                      >
                        <Link to={pendingReviewLink(row)}>
                          <ArrowUpRight className="h-4 w-4" />
                        </Link>
                      </Button>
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
    </div>
  );
}
