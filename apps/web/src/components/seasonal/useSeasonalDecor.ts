import { useMemo, useSyncExternalStore } from "react";

import { usePublicSettings } from "@/lib/api/system-settings";
import {
  resolveSeasonalDecor,
  seasonalRoleOf,
  type ResolvedSeasonalDecor,
  type SeasonalDecorPublic,
} from "@/lib/seasonal-decor";
import { useAuthStore } from "@/stores/auth";
import { useSeasonalStore } from "@/stores/seasonal";

const REDUCED_MOTION = "(prefers-reduced-motion: reduce)";

function subscribeReducedMotion(onChange: () => void): () => void {
  const mq = typeof window !== "undefined" ? window.matchMedia?.(REDUCED_MOTION) : undefined;
  mq?.addEventListener("change", onChange);
  return () => mq?.removeEventListener("change", onChange);
}

function readReducedMotion(): boolean {
  return typeof window !== "undefined" && !!window.matchMedia?.(REDUCED_MOTION).matches;
}

export function usePrefersReducedMotion(): boolean {
  return useSyncExternalStore(subscribeReducedMotion, readReducedMotion, () => false);
}

/** Server sozlamasi (`/system-settings/public` → `seasonal_decor`); eski serverda — null. */
export function useSeasonalConfig(): SeasonalDecorPublic | null {
  const { data } = usePublicSettings();
  return data?.seasonal_decor ?? null;
}

/**
 * Joriy foydalanuvchi uchun bezak: server sozlamasi + rol + «Profilim»dagi tanlov +
 * `prefers-reduced-motion`. Bezak yo'q bo'lsa — null (hech narsa chizilmaydi, chunk yuklanmaydi).
 */
export function useSeasonalDecor(): ResolvedSeasonalDecor | null {
  const cfg = useSeasonalConfig();
  const role = useAuthStore((s) => seasonalRoleOf(s.user?.role));
  const optOut = useSeasonalStore((s) => s.optOut);
  const reducedMotion = usePrefersReducedMotion();
  return useMemo(
    () => resolveSeasonalDecor({ cfg, role, optOut, reducedMotion }),
    [cfg, role, optOut, reducedMotion],
  );
}
