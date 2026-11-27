import { AlertTriangle, ArrowRight } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { useAttendanceWarnings } from "@/lib/api/attendance-control";

/**
 * Super Admin bosh sahifasi: past davomat ogohlantirishlari soni (2026-11-26).
 * Faqat davomat nazorati yoqilgan va hali cheklanmagan ogohlantirish bo'lsa ko'rinadi.
 */
export function AttendanceWarningsBanner({ enabled }: { enabled: boolean }) {
  const { t } = useTranslation();
  const { data } = useAttendanceWarnings({ enabled });
  const open = (data?.items ?? []).filter((w) => !w.restricted).length;
  if (!enabled || !data?.enabled || open === 0) return null;
  return (
    <Alert variant="destructive">
      <AlertTriangle className="h-4 w-4" />
      <AlertDescription className="flex flex-wrap items-center gap-3">
        <span className="font-medium">
          {t("attendanceControl.banner", { count: open, n: data.threshold })}
        </span>
        <Link
          to="/admin/access-restrictions?view=warnings"
          className="inline-flex items-center gap-1 font-semibold underline-offset-2 hover:underline"
        >
          {t("attendanceControl.bannerOpen")}
          <ArrowRight className="h-3.5 w-3.5" />
        </Link>
      </AlertDescription>
    </Alert>
  );
}
