import { useTranslation } from "react-i18next";

import { Badge, type BadgeProps } from "@/components/ui/badge";
import type { StudentStatus } from "@/lib/api/types";

const STATUS_LABEL_KEY: Record<StudentStatus, string> = {
  studying: "studentsStudentsFilters.statusStudying",
  graduated: "studentsStudentsFilters.statusGraduated",
  expelled: "studentsStudentsFilters.statusExpelled",
  academic_leave: "studentsStudentsFilters.statusAcademicLeave",
};

const STATUS_VARIANT: Record<StudentStatus, NonNullable<BadgeProps["variant"]>> = {
  studying: "success",
  graduated: "secondary",
  expelled: "destructive",
  academic_leave: "warning",
};

export function StudentStatusBadge({ status }: { status: StudentStatus }) {
  const { t } = useTranslation();
  return <Badge variant={STATUS_VARIANT[status]}>{t(STATUS_LABEL_KEY[status])}</Badge>;
}

/** 2-OTM: yo'nalish amaliyoti saytda o'tkazilmaydi — biriktirilmaydi, jami talabalarda sanaladi. */
export function PracticeExemptBadge() {
  const { t } = useTranslation();
  return (
    <Badge
      variant="outline"
      className="border-sky-500/40 text-sky-700 dark:text-sky-300"
      title={t("practiceExempt.badgeTitle")}
    >
      {t("practiceExempt.badge")}
    </Badge>
  );
}
