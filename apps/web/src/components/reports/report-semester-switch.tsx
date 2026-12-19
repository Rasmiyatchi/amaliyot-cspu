import { useTranslation } from "react-i18next";

import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { Semester } from "@/lib/api/types";

export type ReportSemesterView = "all" | Semester;

/**
 * Hisobotlar sahifasining tepasidagi almashtirgich (TZ 2026-12-19, B):
 * «Barcha hisobotlar» | «Kuzgi semestr hisobotlari» | «Yakuniy hisobotlar (bahorgi)».
 * Kuzgi biriktirishning yakuniy hisoboti — kuzgi semestr hisoboti; semestr bo'sh bo'lsa
 * backend uni sanadan aniqlaydi. «Barchasi» — avvalgi ko'rinish (semestrsizlar ham).
 */
export function ReportSemesterSwitch({
  value,
  onChange,
}: {
  value: ReportSemesterView;
  onChange: (view: ReportSemesterView) => void;
}) {
  const { t } = useTranslation();
  return (
    <Tabs value={value} onValueChange={(v) => onChange(v as ReportSemesterView)} className="mb-4">
      <TabsList className="h-auto flex-wrap">
        <TabsTrigger value="all">{t("reportSemester.switch.all")}</TabsTrigger>
        <TabsTrigger value="fall">{t("reportSemester.switch.fall")}</TabsTrigger>
        <TabsTrigger value="spring">{t("reportSemester.switch.spring")}</TabsTrigger>
      </TabsList>
    </Tabs>
  );
}
