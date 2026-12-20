import ky, { HTTPError } from "ky";

import i18n from "@/i18n";
import { useAuthStore } from "@/stores/auth";

// 401 bo'lsa refresh qilinmaydigan endpointlar: login (noto'g'ri parol), refresh va
// logout (aylanma chaqiruv). /auth/me, parol almashtirish, avatar — oddiy endpointlar:
// access token muddati tugaganda ular ham refresh qilib qayta yuborilishi kerak.
const NO_REFRESH_PATHS = [
  "/api/v1/auth/login",
  "/api/v1/auth/refresh",
  "/api/v1/auth/logout",
  "/api/v1/auth/forgot-password",
];

function skipsRefresh(pathname: string): boolean {
  return NO_REFRESH_PATHS.includes(pathname.replace(/\/+$/, ""));
}

/**
 * 423 Locked — super admin shu foydalanuvchi/guruh uchun kirishni to'xtatgan. Javobdagi rejim
 * store'ga yoziladi; MaintenanceGuard butun ekranni yopadi ("texnik ishlar" yoki "cheklangan").
 */
async function captureRestriction(response: Response): Promise<void> {
  if (response.status !== 423) return;
  try {
    const body = (await response.clone().json()) as {
      code?: unknown;
      mode?: unknown;
      message?: unknown;
      ends_at?: unknown;
    };
    if (body.code !== "access_restricted") return;
    useAuthStore.getState().setRestriction({
      mode: body.mode === "maintenance" ? "maintenance" : "restricted",
      message: typeof body.message === "string" ? body.message : null,
      ends_at: typeof body.ends_at === "string" ? body.ends_at : null,
    });
  } catch {
    /* JSON emas */
  }
}

/**
 * HTTP klient — Authorization header va 401 da avto-refresh bilan.
 *
 * Oqim:
 *  1. beforeRequest: store'dan accessToken olib, `Authorization: Bearer ...` qo'shiladi
 *  2. 401 qaytsa va bu auth endpoint bo'lmasa → /auth/refresh chaqiriladi
 *     (bir vaqtda kelgan bir nechta 401 BITTA refresh so'rovini kutadi — single-flight)
 *  3. Yangi access token bilan original so'rov qayta yuboriladi
 *  4. Refresh aniq 401/403 qaytarsa → auth store tozalanadi (login'ga yo'naltiriladi).
 *     Tarmoq xatosi (fetch throw, 5xx) bo'lsa — store SAQLANADI: internet uzilgani
 *     foydalanuvchini chiqarib yuborishga sabab bo'lmasligi kerak.
 *
 * `beforeError` server `detail`ini `error.message`ga yozadi; `error.response.status`
 * o'zgarishsiz qoladi — UI status bo'yicha xabarni ajrata oladi.
 */
export const api = ky.create({
  prefixUrl: "/api",
  credentials: "include",
  timeout: 10_000,
  retry: 0, // biz o'zimiz retry qilamiz
  hooks: {
    beforeRequest: [
      (request) => {
        const token = useAuthStore.getState().accessToken;
        if (token) request.headers.set("Authorization", `Bearer ${token}`);
        // Backend xato xabarlarini joriy tilda qaytarsin
        request.headers.set("Accept-Language", i18n.language.startsWith("ru") ? "ru" : "uz");
      },
    ],
    beforeError: [
      async (error) => {
        try {
          const body = (await error.response.clone().json()) as { detail?: unknown };
          if (body.detail) {
            const detail = body.detail;
            error.message =
              typeof detail === "string"
                ? detail
                : Array.isArray(detail)
                  ? detail
                      .map((e: unknown) =>
                        e && typeof e === "object" && "msg" in e
                          ? String((e as { msg: unknown }).msg)
                          : JSON.stringify(e),
                      )
                      .join(", ")
                  : JSON.stringify(detail);
          }
        } catch {
          /* JSON emas */
        }
        return error;
      },
    ],
    afterResponse: [
      async (request, options, response) => {
        await captureRestriction(response);
        if (response.status !== 401) return;
        // login/refresh/logout'dan 401 kelsa — retry qilmaymiz (cycle oldini olish)
        if (skipsRefresh(new URL(request.url).pathname)) return;

        const outcome = await refreshAccessToken();
        if (!outcome.token) {
          // Faqat server sessiyani aniq rad etganda chiqaramiz
          if (outcome.definitive) useAuthStore.getState().clear();
          return;
        }

        // Yangi token bilan qayta urinish. Chaqiruvchining timeout'i saqlanadi (masalan, davomat
        // 30 s, skan yuklash 120 s). Xato javob bu yerda tashlanmaydi: tashqi so'rov uni HTTPError
        // qiladi va `beforeError` server matnini (masalan, "masofa 350 m") xabarga yozadi.
        const retryRequest = request.clone();
        retryRequest.headers.set("Authorization", `Bearer ${outcome.token}`);
        // `timeout` normallashtirilgan opsiyalarda bor, lekin ky tiplarida e'lon qilinmagan
        const callerTimeout = (options as { timeout?: number | false }).timeout ?? 10_000;
        return ky(retryRequest, { timeout: callerTimeout, retry: 0, throwHttpErrors: false });
      },
    ],
  },
});

type RefreshOutcome = { token: string; definitive: false } | { token: null; definitive: boolean }; // definitive=true → server 401/403 (sessiya yo'q)

let refreshPromise: Promise<RefreshOutcome> | null = null;

/**
 * Single-flight refresh: birinchi chaqiruv so'rovni boshlaydi, qolganlari
 * o'sha promise'ni kutadi. Tugagach keyingi 401 uchun yangisi ochiladi.
 */
function refreshAccessToken(): Promise<RefreshOutcome> {
  if (!refreshPromise) {
    refreshPromise = performRefresh().finally(() => {
      refreshPromise = null;
    });
  }
  return refreshPromise;
}

// ─── Xom fetch uchun yordamchilar (fayl yuklab olish / multipart yuklash) ───────────
//
// ky blob/multipart uchun ham ishlaydi, lekin ko'p joyda Content-Disposition fayl nomi va
// streaming kerak bo'lgani uchun xom `fetch` ishlatilgan. Ular token muddati tugaganda
// (15 daqiqa) 401 olib yiqilardi. Endi hammasi `authFetch` orqali: token qo'shiladi,
// 401 bo'lsa umumiy (single-flight) refresh kutiladi va so'rov bir marta qayta yuboriladi.

function authHeaders(base?: HeadersInit): Headers {
  const headers = new Headers(base);
  const token = useAuthStore.getState().accessToken;
  if (token) headers.set("Authorization", `Bearer ${token}`);
  headers.set("Accept-Language", i18n.language.startsWith("ru") ? "ru" : "uz");
  return headers;
}

export type Fetcher = (input: string, init: RequestInit) => Promise<Response>;

const browserFetch: Fetcher = (input, init) => fetch(input, init);

/**
 * Token bilan fetch. 401 → refresh → bir marta qayta urinish. Body qayta o'qiladigan
 * bo'lishi kerak (FormData, string, Blob — ha; ReadableStream — yo'q).
 * `fetcher` — fayl yuklashda progress beradigan XHR o'rami (`lib/upload.ts`).
 */
export async function authFetch(
  input: string,
  init: RequestInit = {},
  fetcher: Fetcher = browserFetch,
): Promise<Response> {
  const doFetch = () =>
    fetcher(input, { credentials: "include", ...init, headers: authHeaders(init.headers) });
  const res = await doFetch();
  await captureRestriction(res);
  if (res.status !== 401 || skipsRefresh(new URL(input, window.location.origin).pathname)) {
    return res;
  }

  const outcome = await refreshAccessToken();
  if (!outcome.token) {
    if (outcome.definitive) useAuthStore.getState().clear();
    return res;
  }
  return doFetch();
}

/** Javobdan foydalanuvchiga ko'rsatiladigan xato matni (server `detail`i yoki fallback). */
export async function readErrorDetail(res: Response, fallback: string): Promise<string> {
  try {
    const body = (await res.clone().json()) as { detail?: unknown };
    const detail = body.detail;
    if (typeof detail === "string" && detail) return detail;
    if (Array.isArray(detail)) {
      const parts = detail
        .map((e: unknown) =>
          e && typeof e === "object" && "msg" in e ? String((e as { msg: unknown }).msg) : "",
        )
        .filter(Boolean);
      if (parts.length) return parts.join(", ");
    }
  } catch {
    /* JSON emas */
  }
  return fallback;
}

/** Content-Disposition'dan fayl nomi (RFC 5987 `filename*=UTF-8''...` ham). */
export function filenameFromDisposition(disposition: string | null, fallback: string): string {
  if (!disposition) return fallback;
  const star = disposition.match(/filename\*\s*=\s*(?:UTF-8|utf-8)''([^;]+)/);
  if (star?.[1]) {
    try {
      return decodeURIComponent(star[1].trim().replace(/^"|"$/g, ""));
    } catch {
      /* noto'g'ri kodlangan — oddiy nomga tushamiz */
    }
  }
  const plain = disposition.match(/filename\s*=\s*"?([^";]+)"?/);
  return plain?.[1]?.trim() || fallback;
}

/** Blob'ni brauzerda fayl sifatida saqlash. */
export function saveBlob(blob: Blob, filename: string): void {
  const blobUrl = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = blobUrl;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  // Ba'zi brauzerlar (Safari) yuklashni boshlashdan oldin URL bekor qilinsa xato beradi
  setTimeout(() => URL.revokeObjectURL(blobUrl), 30_000);
}

/**
 * GET → faylni yuklab olish. Xato bo'lsa server `detail`i bilan Error tashlaydi.
 * `fallbackName` — server fayl nomini bermasa.
 */
export async function downloadFile(
  url: string,
  fallbackName: string,
  errorFallback: string,
): Promise<void> {
  const res = await authFetch(url);
  if (!res.ok) throw new Error(await readErrorDetail(res, errorFallback));
  const filename = filenameFromDisposition(res.headers.get("content-disposition"), fallbackName);
  saveBlob(await res.blob(), filename);
}

async function performRefresh(): Promise<RefreshOutcome> {
  try {
    const res = await fetch("/api/v1/auth/refresh", {
      method: "POST",
      credentials: "include",
    });
    if (res.status === 401 || res.status === 403) return { token: null, definitive: true };
    if (!res.ok) return { token: null, definitive: false };
    const data = (await res.json()) as { access_token?: unknown };
    if (typeof data.access_token !== "string" || !data.access_token) {
      return { token: null, definitive: false };
    }
    useAuthStore.getState().setToken(data.access_token);
    return { token: data.access_token, definitive: false };
  } catch {
    // Tarmoq xatosi / timeout — sessiya haqida hech narsa deya olmaymiz
    return { token: null, definitive: false };
  }
}

export { HTTPError };
