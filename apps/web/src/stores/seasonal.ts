import { create } from "zustand";

/**
 * Mavsumiy bezak — foydalanuvchining «bezakni o'chirish» tanlovi. Faqat shu qurilmada
 * (localStorage), server'ga yozilmaydi. `stores/theme.ts` usulida.
 */
const STORAGE_KEY = "chdpu.seasonal.optOut";

function readOptOut(): boolean {
  try {
    return localStorage.getItem(STORAGE_KEY) === "1";
  } catch {
    return false;
  }
}

type SeasonalState = {
  optOut: boolean;
  setOptOut: (optOut: boolean) => void;
};

export const useSeasonalStore = create<SeasonalState>((set) => ({
  optOut: typeof window !== "undefined" ? readOptOut() : false,
  setOptOut: (optOut) => {
    try {
      if (optOut) localStorage.setItem(STORAGE_KEY, "1");
      else localStorage.removeItem(STORAGE_KEY);
    } catch {
      /* xususiy rejim — faqat joriy sessiyada ishlaydi */
    }
    set({ optOut });
  },
}));

if (typeof window !== "undefined") {
  // Boshqa tabda o'zgartirilsa — shu tab ham moslashadi
  window.addEventListener("storage", (e) => {
    if (e.key !== STORAGE_KEY) return;
    useSeasonalStore.setState({ optOut: e.newValue === "1" });
  });
}
