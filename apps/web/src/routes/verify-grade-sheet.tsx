import {
  AlertCircle,
  CheckCircle2,
  ClipboardCheck,
  Loader2,
  RotateCw,
  XCircle,
} from "lucide-react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { useParams } from "react-router-dom";

import { formatTashkentDateTime } from "@/components/attendance/attendance-date-utils";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { dateLocale } from "@/i18n";
import { useVerifyGradeSheet, VerifyGradeSheetError } from "@/lib/api/grade-sheet";
import type { GradeSheetVerifyRow } from "@/lib/api/types";

/** Ball: «9/10»; qo'yilmagan — «—» (qog'ozdagi kabi). */
function Score({ value, max }: { value: number | null; max: number | null }) {
  if (value === null) return <span className="text-muted-foreground">—</span>;
  return (
    <span className="tabular-nums">
      {value}
      {max !== null && <span className="text-muted-foreground">/{max}</span>}
    </span>
  );
}

function Total({ row }: { row: GradeSheetVerifyRow }) {
  return (
    <span className="font-medium">
      <Score value={row.total} max={row.total_max} />
      {row.total !== null && row.total_mismatch && <span className="text-destructive">*</span>}
    </span>
  );
}

function Grade({ value }: { value: number | null }) {
  return <span className="text-base font-bold tabular-nums">{value ?? "—"}</span>;
}

/**
 * Baholash qaydnomasining ochiq QR tekshiruvi (TZ 2026-12-17, B) — auth yo'q, layout yo'q.
 * QR odatda telefondan skanerlanadi: kichik ekranda har talaba alohida karta, kattasida jadval.
 */
export function VerifyGradeSheetPage() {
  const { t } = useTranslation();
  const { token } = useParams<{ token: string }>();
  const { data, isPending, error, refetch, isFetching } = useVerifyGradeSheet(token ?? null);
  // Faqat 404 "hujjat topilmadi"; tarmoq/server xatosida "qayta urinib ko'ring"
  const notFound = error instanceof VerifyGradeSheetError ? error.notFound : !!error;
  const hasMismatch = data?.rows.some((r) => r.total !== null && r.total_mismatch) ?? false;

  const scoreCells = (r: GradeSheetVerifyRow): { label: string; value: ReactNode }[] => [
    {
      label: t("verifyGradeSheet.col.attendance"),
      value: <Score value={r.attendance_score} max={r.attendance_max} />,
    },
    {
      label: t("verifyGradeSheet.col.tasks"),
      value: <Score value={r.tasks_score} max={r.tasks_max} />,
    },
    {
      label: t("verifyGradeSheet.col.report"),
      value: <Score value={r.report_score} max={r.report_max} />,
    },
    { label: t("verifyGradeSheet.col.total"), value: <Total row={r} /> },
  ];

  return (
    <div className="min-h-screen bg-muted/30 py-6 sm:py-10">
      <div className="container max-w-4xl">
        <div className="mb-6 flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-primary/10">
            <ClipboardCheck className="h-5 w-5 text-primary" />
          </div>
          <div>
            <h1 className="text-xl font-semibold">{t("verifyGradeSheet.title")}</h1>
            <p className="text-sm text-muted-foreground">{t("verify.subtitle")}</p>
          </div>
        </div>

        {isPending && (
          <Card>
            <CardContent className="flex h-40 items-center justify-center">
              <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
            </CardContent>
          </Card>
        )}

        {error && notFound && (
          <Alert variant="destructive">
            <XCircle className="h-4 w-4" />
            <AlertTitle>{t("verifyGradeSheet.notFoundTitle")}</AlertTitle>
            <AlertDescription>{t("verifyGradeSheet.notFoundDesc")}</AlertDescription>
          </Alert>
        )}

        {error && !notFound && (
          <Alert>
            <AlertCircle className="h-4 w-4" />
            <AlertTitle>{t("verify.checkFailedTitle")}</AlertTitle>
            <AlertDescription className="space-y-3">
              <p>{t("verify.checkFailed")}</p>
              <Button
                size="sm"
                variant="outline"
                className="gap-2"
                onClick={() => void refetch()}
                disabled={isFetching}
              >
                {isFetching ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <RotateCw className="h-4 w-4" />
                )}
                {t("verify.retry")}
              </Button>
            </AlertDescription>
          </Alert>
        )}

        {data && (
          <div className="space-y-4">
            <Alert variant="success">
              <CheckCircle2 className="h-4 w-4" />
              <AlertTitle>{t("verifyGradeSheet.valid")}</AlertTitle>
              <AlertDescription>{t("verifyGradeSheet.validDesc")}</AlertDescription>
            </Alert>

            <Card>
              <CardHeader className="pb-3">
                <p className="text-xs text-muted-foreground">{t("verifyGradeSheet.number")}</p>
                <CardTitle className="font-mono text-lg">{data.number}</CardTitle>
              </CardHeader>
              <CardContent className="text-sm">
                {/* Telefonda yorliq ustuni torroq (so'z bo'linmaydi) — qiymatga ko'proq joy */}
                <dl className="grid grid-cols-[fit-content(110px)_minmax(0,1fr)] gap-x-3 gap-y-1.5 break-words sm:grid-cols-[minmax(0,150px)_minmax(0,1fr)]">
                  <dt className="text-muted-foreground">{t("verifyGradeSheet.createdAt")}</dt>
                  <dd>{formatTashkentDateTime(data.created_at, dateLocale())}</dd>
                  <dt className="text-muted-foreground">{t("verifyGradeSheet.supervisor")}</dt>
                  <dd className="font-medium">{data.supervisor_name ?? "—"}</dd>
                  {data.academic_year && (
                    <>
                      <dt className="text-muted-foreground">
                        {t("verifyGradeSheet.academicYear")}
                      </dt>
                      <dd>{data.academic_year}</dd>
                    </>
                  )}
                  {data.semester && (
                    <>
                      <dt className="text-muted-foreground">{t("verifyGradeSheet.semester")}</dt>
                      <dd>{data.semester}</dd>
                    </>
                  )}
                  <dt className="text-muted-foreground">{t("verifyGradeSheet.studentsCount")}</dt>
                  <dd>{data.students_count}</dd>
                </dl>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-base">{t("verifyGradeSheet.rowsTitle")}</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                {/* Telefon/planshet: har talaba — karta (9 ustunli jadval ~740px talab qiladi) */}
                <ol className="space-y-2 lg:hidden">
                  {data.rows.map((r, i) => (
                    <li key={`${i}-${r.student}`} className="rounded-lg border bg-background p-3">
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0 break-words">
                          <p className="font-medium">
                            {i + 1}. {r.student}
                          </p>
                          <p className="text-xs text-muted-foreground">
                            {[r.group, r.practice].filter(Boolean).join(" · ") || "—"}
                          </p>
                        </div>
                        <div className="shrink-0 text-right">
                          <p className="text-[11px] text-muted-foreground">
                            {t("verifyGradeSheet.col.grade")}
                          </p>
                          <Grade value={r.grade5} />
                        </div>
                      </div>
                      <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-xs md:grid-cols-4">
                        {/* Tor ekranda (≈320px) qiymat sig'masa yorliq ostiga o'tadi — ustma-ust tushmaydi */}
                        {scoreCells(r).map(({ label, value }) => (
                          <div key={label} className="flex flex-wrap gap-x-2">
                            <dt className="text-muted-foreground">{label}</dt>
                            <dd className="ml-auto">{value}</dd>
                          </div>
                        ))}
                      </dl>
                    </li>
                  ))}
                </ol>

                {/* Katta ekran: qog'ozdagi kabi jadval */}
                <div className="hidden overflow-x-auto lg:block">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead className="w-10 text-center">№</TableHead>
                        <TableHead>{t("verifyGradeSheet.col.student")}</TableHead>
                        <TableHead>{t("verifyGradeSheet.col.group")}</TableHead>
                        <TableHead>{t("verifyGradeSheet.col.practice")}</TableHead>
                        <TableHead className="text-center">
                          {t("verifyGradeSheet.col.attendance")}
                        </TableHead>
                        <TableHead className="text-center">
                          {t("verifyGradeSheet.col.tasks")}
                        </TableHead>
                        <TableHead className="text-center">
                          {t("verifyGradeSheet.col.report")}
                        </TableHead>
                        <TableHead className="text-center">
                          {t("verifyGradeSheet.col.total")}
                        </TableHead>
                        <TableHead className="text-center">
                          {t("verifyGradeSheet.col.grade")}
                        </TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {data.rows.map((r, i) => (
                        <TableRow key={`${i}-${r.student}`}>
                          <TableCell className="text-center text-muted-foreground">
                            {i + 1}
                          </TableCell>
                          <TableCell className="whitespace-nowrap font-medium">
                            {r.student}
                          </TableCell>
                          <TableCell>{r.group ?? "—"}</TableCell>
                          <TableCell>{r.practice ?? "—"}</TableCell>
                          <TableCell className="text-center">
                            <Score value={r.attendance_score} max={r.attendance_max} />
                          </TableCell>
                          <TableCell className="text-center">
                            <Score value={r.tasks_score} max={r.tasks_max} />
                          </TableCell>
                          <TableCell className="text-center">
                            <Score value={r.report_score} max={r.report_max} />
                          </TableCell>
                          <TableCell className="text-center">
                            <Total row={r} />
                          </TableCell>
                          <TableCell className="text-center">
                            <Grade value={r.grade5} />
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>

                <div className="space-y-1 text-xs text-muted-foreground">
                  <p>{t("verifyGradeSheet.emptyNote")}</p>
                  {hasMismatch && <p>{t("verifyGradeSheet.mismatchNote")}</p>}
                  <p>{t("verifyGradeSheet.privacyNote")}</p>
                </div>
              </CardContent>
            </Card>
          </div>
        )}

        <p className="mt-6 text-center text-xs text-muted-foreground">{t("verify.footer")}</p>
      </div>
    </div>
  );
}
