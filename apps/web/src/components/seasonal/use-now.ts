import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import type { CountdownLabels } from "@/lib/seasonal-decor";

/** Joriy vaqt — har `intervalMs` da yangilanadi (sanoq yarim tundan keyin ham to'g'ri bo'lsin). */
export function useNow(intervalMs = 10 * 60_000): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), intervalMs);
    return () => window.clearInterval(id);
  }, [intervalMs]);
  return now;
}

/** Sanoq matnlari — i18n (`seasonal.countdown.*`). */
export function useCountdownLabels(): CountdownLabels {
  const { t } = useTranslation();
  return {
    greeting: t("seasonal.countdown.greeting"),
    greetingShort: t("seasonal.countdown.greetingShort"),
    days: (n) => t("seasonal.countdown.days", { count: n }),
    daysShort: (n) => t("seasonal.countdown.daysShort", { count: n }),
  };
}
