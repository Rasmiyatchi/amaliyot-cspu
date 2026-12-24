/**
 * Mavsumiy bezak — lazy o'rovchilar. Bezak `null` bo'lsa hech narsa chizilmaydi va bezak
 * chunk'i (kod + CSS) umuman yuklanmaydi.
 */
import { lazy, Suspense } from "react";

import type { ResolvedSeasonalDecor } from "@/lib/seasonal-decor";

const BannerFx = lazy(() => import("./banner-fx"));
const PageFx = lazy(() => import("./page-fx"));

/** Banner (`.dash-welcome`) ichidagi qatlam — banner'ning birinchi bolasi sifatida. */
export function SeasonalBanner({ decor }: { decor: ResolvedSeasonalDecor }) {
  return (
    <Suspense fallback={null}>
      <BannerFx decor={decor} />
    </Suspense>
  );
}

/** Sahifa ustidagi shaffof qatlam — faqat `scope = "page"` va uchta bosh sahifada. */
export function SeasonalPageLayer({ decor }: { decor: ResolvedSeasonalDecor | null }) {
  if (!decor || decor.scope !== "page") return null;
  return (
    <Suspense fallback={null}>
      <PageFx decor={decor} />
    </Suspense>
  );
}
