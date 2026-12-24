import { useLayoutEffect } from "react";

/**
 * Animatsiya sikllarini umumiy vaqt to'riga tekislash (6.5 — telefonda uzoq vazifa yo'q).
 *
 * React ildizda `animationiteration` hodisasini tinglaydi, shuning uchun brauzer har bir CSS
 * animatsiyaning sikl chegarasida main-thread kadrini chiqaradi va o'sha kadrda barcha ishlayotgan
 * animatsiyalarning uslubini qayta hisoblaydi. Yuzlab zarra har xil davomiylik/kechikish bilan
 * aylansa, chegaralar deyarli har kadrga to'g'ri keladi (4× sekin CPU da ~45% band, uzoq vazifalar).
 *
 * Yechim: davomiylik va kechikish 0.25 s ga yaxlitlanadi (ko'zga sezilmaydi), boshlanish vaqti esa
 * `document.timeline` ning 0.25 s li to'riga suriladi. Natijada barcha chegaralar bir kadrda
 * to'planadi — sekundiga ko'pi bilan 4 ta qo'shimcha kadr. Faqat cheksiz CSS animatsiyalar;
 * bir martalik (uchqunlar) va transition'lar tegilmaydi.
 */
const GRID_MS = 250;
const DECOR_ROOTS = ".sd-fx, .sd-page, .sd-x, .sd-cane";

const snap = (ms: number) => Math.round(ms / GRID_MS) * GRID_MS;

export function syncSeasonalAnimations(): void {
  if (typeof document.getAnimations !== "function" || typeof CSSAnimation === "undefined") return;
  const now = document.timeline?.currentTime;
  if (typeof now !== "number") return;
  for (const a of document.getAnimations()) {
    if (!(a instanceof CSSAnimation) || a.playState !== "running") continue;
    const effect = a.effect;
    const target = effect instanceof KeyframeEffect ? effect.target : null;
    if (!effect || !target?.closest(DECOR_ROOTS)) continue;
    const timing = effect.getTiming();
    if (timing.iterations !== Infinity || typeof timing.duration !== "number") continue;
    const duration = Math.max(GRID_MS, snap(timing.duration));
    const delay = snap(timing.delay ?? 0);
    if (duration !== timing.duration || delay !== timing.delay) {
      effect.updateTiming({ duration, delay });
    }
    const start = a.startTime;
    // ishlayotgani eng yaqin to'r nuqtasiga (≤ 0.125 s siljish), yangisi joriy to'r nuqtasiga
    const aligned = typeof start === "number" ? snap(start) : Math.floor(now / GRID_MS) * GRID_MS;
    if (start !== aligned) a.startTime = aligned;
  }
}

/** Bezak komponenti har chizilganda (birinchi bo'yashdan oldin) yangi animatsiyalarni tekislaydi. */
export function useSeasonalSync(): void {
  useLayoutEffect(() => {
    try {
      syncSeasonalAnimations();
    } catch {
      /* eski brauzer — bezak baribir ishlaydi, faqat tekislanmaydi */
    }
  });
}
