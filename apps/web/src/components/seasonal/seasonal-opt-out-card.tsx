import { Snowflake } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Card, CardContent } from "@/components/ui/card";
import { seasonalRoleOf } from "@/lib/seasonal-decor";
import { useAuthStore } from "@/stores/auth";
import { useSeasonalStore } from "@/stores/seasonal";

import { useSeasonalConfig } from "./useSeasonalDecor";

/**
 * «Profilim» — foydalanuvchi mavsumiy bezakni o'zi o'chiradi. Faqat bezak faol, admin ruxsat
 * bergan va foydalanuvchi paneli ro'yxatda bo'lsa ko'rinadi. Tanlov faqat shu qurilmada
 * (localStorage), server'ga yozilmaydi.
 */
export function SeasonalOptOutCard() {
  const { t } = useTranslation();
  const cfg = useSeasonalConfig();
  const role = useAuthStore((s) => seasonalRoleOf(s.user?.role));
  const optOut = useSeasonalStore((s) => s.optOut);
  const setOptOut = useSeasonalStore((s) => s.setOptOut);

  if (!cfg?.active || !cfg.user_opt_out || !role || !cfg.roles.includes(role)) return null;

  return (
    <Card>
      <CardContent className="pt-6">
        <label className="flex cursor-pointer items-start justify-between gap-3">
          <span className="flex items-start gap-2">
            <Snowflake className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" />
            <span>
              <span className="block text-sm font-medium">{t("seasonal.profile.title")}</span>
              <span className="block text-xs text-muted-foreground">
                {t("seasonal.profile.hint")}
              </span>
            </span>
          </span>
          <input
            type="checkbox"
            role="switch"
            className="mt-0.5 h-4 w-4 shrink-0 accent-primary"
            checked={!optOut}
            onChange={(e) => setOptOut(!e.target.checked)}
            aria-checked={!optOut}
          />
        </label>
      </CardContent>
    </Card>
  );
}
