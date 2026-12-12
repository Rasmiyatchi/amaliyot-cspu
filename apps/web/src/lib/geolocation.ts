/**
 * Geolokatsiya yordamchisi — talaba davomati (check-in/out) uchun.
 *
 * Arzon Android telefonlarda GPS birinchi fix'ni sekin va noaniq beradi.
 * Shu sababli `acquirePosition` bitta `getCurrentPosition` o'rniga
 * `watchPosition` bilan eng yaxshi fix'ni to'playdi:
 *   - aniqlik ≤ desiredAccuracyM bo'lishi bilan darhol qaytadi;
 *   - maxWaitMs tugasa — ko'rilgan eng yaxshi fix qaytadi;
 *   - umuman fix bo'lmasa — bitta past-aniqlikdagi (tarmoq) fallback so'rov;
 *   - joylashuv xizmati o'chiq (ketma-ket POSITION_UNAVAILABLE, fix yo'q) — kutmasdan fallback;
 *   - har doim `clearWatch` qilinadi.
 * `minWaitMs` berilsa (kelish/ketish) aniqlik yetgan bo'lsa ham shuncha vaqt o'lchov yig'iladi:
 * barcha o'lchovlar `samples`da serverga ketadi — soxta GPS izlarini aniqlash uchun
 * (haqiqiy GPS har o'lchovda biroz "titraydi", Fake GPS ilovasi ko'pincha qotib turadi).
 *
 * Xatolar `GeoError` ko'rinishida: `code` + lokalizatsiyalangan `message` + `help`
 * (platformaga mos qadamlar: Android Chrome / iOS Safari / desktop). UI matnni
 * render paytida `geoErrorTexts(code)` orqali olishi kerak — til almashsa ham to'g'ri bo'ladi.
 */
import i18n from "@/i18n";
import type { GeoSample } from "@/lib/api/types";

export type GeoPermissionState = "granted" | "denied" | "prompt" | "unsupported" | "unknown";

export type GeoFix = {
  lat: number;
  lng: number;
  /** metrda (95% radius) */
  accuracy: number;
  timestamp: number;
  /** Kuzatuv davomidagi barcha o'lchovlar (tartib bo'yicha, ko'pi bilan MAX_SAMPLES) */
  samples?: GeoSample[];
};

export type GeoErrorCode = "denied" | "unavailable" | "timeout" | "unsupported" | "insecure";

export class GeoError extends Error {
  readonly code: GeoErrorCode;
  /** Foydalanuvchi nima qilishi kerakligi — qadamlar, \n bilan ajratilgan */
  readonly help: string;

  constructor(code: GeoErrorCode) {
    const texts = geoErrorTexts(code);
    super(texts.message);
    this.name = "GeoError";
    this.code = code;
    this.help = texts.help;
  }
}

export type AcquireOptions = {
  /** Shu aniqlikka yetganda kutmay qaytadi (default 60 m) */
  desiredAccuracyM?: number;
  /** Maksimal kutish (default 20 000 ms) */
  maxWaitMs?: number;
  /** Aniqlik yetgan bo'lsa ham kamida shuncha vaqt o'lchov yig'iladi (default 0) */
  minWaitMs?: number;
  /** Har yangi eng yaxshi fix'da chaqiriladi — UI "hozirgi aniqlik"ni ko'rsatadi */
  onProgress?: (best: GeoFix) => void;
};

export type GeoPlatform = "android" | "ios" | "other";

export function detectGeoPlatform(): GeoPlatform {
  try {
    const ua = navigator.userAgent ?? "";
    if (/Android/i.test(ua)) return "android";
    if (/iPhone|iPad|iPod/i.test(ua)) return "ios";
    // iPadOS "desktop" rejimi: Macintosh + sensorli ekran
    if (/Macintosh/i.test(ua) && (navigator.maxTouchPoints ?? 0) > 1) return "ios";
    return "other";
  } catch {
    return "other";
  }
}

/** Platformaga mos "ruxsat qanday beriladi" qadamlari. */
export function geoPermissionHelp(platform: GeoPlatform = detectGeoPlatform()): string {
  switch (platform) {
    case "android":
      return i18n.t("geo.help.android");
    case "ios":
      return i18n.t("geo.help.ios");
    default:
      return i18n.t("geo.help.desktop");
  }
}

/** Joriy tildagi xabar + yo'riqnoma. Render paytida chaqiring (til almashsa yangilanadi). */
export function geoErrorTexts(code: GeoErrorCode): { message: string; help: string } {
  switch (code) {
    case "denied":
      return { message: i18n.t("geo.error.denied"), help: geoPermissionHelp() };
    case "unavailable":
      return { message: i18n.t("geo.error.unavailable"), help: i18n.t("geo.help.unavailable") };
    case "timeout":
      return { message: i18n.t("geo.error.timeout"), help: i18n.t("geo.help.timeout") };
    case "insecure":
      return { message: i18n.t("geo.error.insecure"), help: i18n.t("geo.help.insecure") };
    case "unsupported":
    default:
      return { message: i18n.t("geo.error.unsupported"), help: i18n.t("geo.help.unsupported") };
  }
}

export async function getGeoPermissionState(): Promise<GeoPermissionState> {
  try {
    if (typeof navigator === "undefined" || !navigator.geolocation) return "unsupported";
    if (!navigator.permissions || typeof navigator.permissions.query !== "function") {
      return "unknown";
    }
    const status = await navigator.permissions.query({ name: "geolocation" });
    if (status.state === "granted" || status.state === "denied" || status.state === "prompt") {
      return status.state;
    }
    return "unknown";
  } catch {
    // Safari eski versiyalari "geolocation" nomini qo'llamaydi
    return "unknown";
  }
}

function toFix(pos: GeolocationPosition): GeoFix {
  return {
    lat: pos.coords.latitude,
    lng: pos.coords.longitude,
    accuracy: Number.isFinite(pos.coords.accuracy) ? pos.coords.accuracy : 9999,
    timestamp: pos.timestamp,
  };
}

/** Serverga yuboriladigan o'lchovlar chegarasi (server 60 tadan ortig'ini rad etadi) */
const MAX_SAMPLES = 30;

const finiteOrNull = (v: number | null | undefined): number | null =>
  typeof v === "number" && Number.isFinite(v) ? v : null;

function toSample(pos: GeolocationPosition): GeoSample {
  const c = pos.coords;
  return {
    lat: c.latitude,
    lng: c.longitude,
    acc: finiteOrNull(c.accuracy),
    alt: finiteOrNull(c.altitude),
    alt_acc: finiteOrNull(c.altitudeAccuracy),
    speed: finiteOrNull(c.speed),
    heading: finiteOrNull(c.heading),
    t: pos.timestamp,
  };
}

function codeFromPositionError(err: GeolocationPositionError): GeoErrorCode {
  switch (err.code) {
    case 1: // PERMISSION_DENIED
      return "denied";
    case 2: // POSITION_UNAVAILABLE
      return "unavailable";
    case 3: // TIMEOUT
    default:
      return "timeout";
  }
}

/**
 * Bitta past-aniqlikdagi (Wi-Fi/tarmoq, 60 s keshga rozi) so'rov — oxirgi urinish.
 * `sawUnavailable` — watch "joylashuv mavjud emas" degan bo'lsa, fallback'ning timeout'i ham
 * aslida o'chiq GPS belgisi: talabaga "GPS'ni yoqing" yo'riqnomasi ko'rsatiladi.
 */
function fallbackPosition(sawUnavailable: boolean): Promise<GeoFix> {
  return new Promise((resolve, reject) => {
    navigator.geolocation.getCurrentPosition(
      (pos) => resolve({ ...toFix(pos), samples: [toSample(pos)] }),
      (err) => {
        const code = codeFromPositionError(err);
        reject(new GeoError(code === "timeout" && sawUnavailable ? "unavailable" : code));
      },
      { enableHighAccuracy: false, maximumAge: 60_000, timeout: 10_000 },
    );
  });
}

/** Fix bo'lmagan holda shuncha POSITION_UNAVAILABLE kelsa — xizmat o'chiq, kutish befoyda. */
const UNAVAILABLE_ERRORS_BEFORE_FALLBACK = 2;

export function acquirePosition(opts: AcquireOptions = {}): Promise<GeoFix> {
  const desired = opts.desiredAccuracyM ?? 60;
  const maxWait = opts.maxWaitMs ?? 20_000;
  const minWait = Math.min(Math.max(opts.minWaitMs ?? 0, 0), maxWait);

  if (typeof window !== "undefined" && window.isSecureContext === false) {
    return Promise.reject(new GeoError("insecure"));
  }
  if (typeof navigator === "undefined" || !navigator.geolocation) {
    return Promise.reject(new GeoError("unsupported"));
  }

  return new Promise<GeoFix>((resolve, reject) => {
    let best: GeoFix | null = null;
    let settled = false;
    let watchId: number | null = null;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let minTimer: ReturnType<typeof setTimeout> | null = null;
    let unavailableErrors = 0;
    const startedAt = Date.now();
    const samples: GeoSample[] = [];

    const cleanup = () => {
      if (timer !== null) clearTimeout(timer);
      timer = null;
      if (minTimer !== null) clearTimeout(minTimer);
      minTimer = null;
      if (watchId !== null) {
        try {
          navigator.geolocation.clearWatch(watchId);
        } catch {
          // ignore
        }
      }
      watchId = null;
    };

    const finish = (run: () => void) => {
      if (settled) return;
      settled = true;
      cleanup();
      run();
    };

    /** Eng yaxshi fix + yig'ilgan o'lchovlar bilan yakunlash */
    const resolveBest = () => {
      const snapshot = best;
      if (snapshot) finish(() => resolve({ ...snapshot, samples: samples.slice() }));
    };

    const onPosition = (pos: GeolocationPosition) => {
      if (settled) return;
      const sample = toSample(pos);
      const last = samples[samples.length - 1];
      // Bir fix ikki marta kelsa — bitta o'lchov
      const duplicate =
        last !== undefined &&
        last.t === sample.t &&
        last.lat === sample.lat &&
        last.lng === sample.lng;
      if (!duplicate && samples.length < MAX_SAMPLES) samples.push(sample);

      const fix = toFix(pos);
      if (!best || fix.accuracy < best.accuracy) {
        best = fix;
        try {
          opts.onProgress?.(fix);
        } catch {
          // UI callback xatosi aniqlashni to'xtatmasin
        }
      }
      if (best.accuracy <= desired) {
        const remaining = minWait - (Date.now() - startedAt);
        if (remaining <= 0) resolveBest();
        else if (minTimer === null) minTimer = setTimeout(resolveBest, remaining);
      }
    };

    const runFallback = () =>
      finish(() => {
        fallbackPosition(unavailableErrors > 0).then(resolve, reject);
      });

    const onError = (err: GeolocationPositionError) => {
      if (settled) return;
      // Ruxsat rad etilgan — kutishdan ma'no yo'q
      if (err.code === 1) {
        finish(() => reject(new GeoError("denied")));
        return;
      }
      // Joylashuv xizmati o'chiq bo'lsa watch har safar POSITION_UNAVAILABLE beradi —
      // 20 s kutmasdan tarmoq fallback'iga o'tamiz (u ham bo'lmasa "GPS'ni yoqing" chiqadi).
      // Bitta xato (iOS'da vaqtinchalik bo'lishi mumkin) yetarli emas.
      if (err.code === 2 && !best) {
        unavailableErrors += 1;
        if (unavailableErrors >= UNAVAILABLE_ERRORS_BEFORE_FALLBACK) runFallback();
      }
      // TIMEOUT va bitta UNAVAILABLE: watch davom etadi, deadline'da hal qilinadi
    };

    const onDeadline = () => {
      if (settled) return;
      if (best) {
        resolveBest();
        return;
      }
      runFallback();
    };

    try {
      watchId = navigator.geolocation.watchPosition(onPosition, onError, {
        enableHighAccuracy: true,
        maximumAge: 0,
        timeout: maxWait,
      });
    } catch {
      finish(() => reject(new GeoError("unavailable")));
      return;
    }
    timer = setTimeout(onDeadline, maxWait);
  });
}

/** Noma'lum xatoni GeoError'ga keltiradi (UI uchun). */
export function toGeoError(err: unknown): GeoError {
  if (err instanceof GeoError) return err;
  if (
    err &&
    typeof err === "object" &&
    "code" in err &&
    typeof (err as { code: unknown }).code === "number"
  ) {
    return new GeoError(codeFromPositionError(err as GeolocationPositionError));
  }
  return new GeoError("unavailable");
}
