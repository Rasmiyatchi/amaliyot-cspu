/**
 * Mavsumiy bezak hodisalari — asosiy oqimdan bezakka bir tomonlama signal.
 * Bezak o'chiq bo'lsa tinglovchi yo'q, hech narsa bo'lmaydi; xato oqimni hech qachon buzmaydi.
 */
export const SEASONAL_EVENT = "chdpu:seasonal";

export type SeasonalEventDetail = { type: "checkin" };

export function emitSeasonalEvent(type: SeasonalEventDetail["type"]): void {
  try {
    window.dispatchEvent(
      new CustomEvent<SeasonalEventDetail>(SEASONAL_EVENT, { detail: { type } }),
    );
  } catch {
    /* bezak — ixtiyoriy; check-in oqimiga ta'sir qilmaydi */
  }
}
