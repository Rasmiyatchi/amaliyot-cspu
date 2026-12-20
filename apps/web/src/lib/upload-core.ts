/**
 * Fayl yuklashning sof mantig'i (2026-12-20). React, i18n va `@/` alias'larsiz yozilgan,
 * shuning uchun node testlarida tekshiriladi (tests/upload-core.test.mjs).
 *
 * Muammo: sekin mobil internetda katta skan (10–30 MB) yuborilayotganda aloqa uzilib qolardi,
 * talaba esa faqat "Server bilan aloqa o'rnatilmadi" degan xabarni ko'rardi.
 *
 * - `sendWithXhr` — `fetch` yuklash jarayonini (progress) bermaydi, shuning uchun XMLHttpRequest
 *   `fetch`ga o'xshatib o'raladi (Response qaytaradi). U progress beradi va uzoq "jim" turib
 *   qolishni (stall) aniqlaydi: mobil brauzer o'lik ulanishni daqiqalab kutib turishi mumkin.
 * - `runWithRetry` — aloqa uzilsa, 1–2 marta o'zi qayta yuboradi. Fayl serverga to'liq yetib
 *   borgan bo'lsa (javobi kelmagan bo'lsa ham) qayta yuborilmaydi: server uni saqlagan bo'lishi
 *   mumkin, qayta yuborish ikkinchi nusxani yaratadi.
 */

export type UploadPhase = "uploading" | "processing" | "retrying";

export type UploadProgress = {
  loaded: number;
  total: number;
  /** 0–100 */
  percent: number;
  phase: UploadPhase;
  /** 1 dan boshlanadi */
  attempt: number;
  maxAttempts: number;
};

export type UploadFailureKind = "tooLarge" | "network" | "cancelled";

/** Foydalanuvchiga ko'rsatiladigan yuklash xatosi (matni `message` da). */
export class UploadError extends Error {
  readonly kind: UploadFailureKind;

  constructor(kind: UploadFailureKind, message: string) {
    super(message);
    this.name = "UploadError";
    this.kind = kind;
  }
}

/**
 * Tarmoq uzildi. `sent` — fayl serverga to'liq yuborib bo'lingan (lekin javob kelmagan);
 * `stalled` — uzoq vaqt hech narsa siljimadi (sayt o'zi to'xtatdi).
 */
export class UploadNetworkError extends Error {
  readonly sent: boolean;
  readonly stalled: boolean;

  constructor(sent: boolean, stalled: boolean) {
    super(stalled ? "Upload stalled" : "Network error");
    this.name = "UploadNetworkError";
    this.sent = sent;
    this.stalled = stalled;
  }
}

export function abortError(): Error {
  return new DOMException("Aborted", "AbortError");
}

export function isAbortError(e: unknown): boolean {
  return typeof e === "object" && e !== null && (e as { name?: unknown }).name === "AbortError";
}

/** Bayt → "850 KB", "9.6 MB", "27 MB" (10 MB dan kattasi butun son). */
export function formatFileSize(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  const mb = bytes / 1024 / 1024;
  return `${mb >= 10 ? Math.round(mb) : mb.toFixed(1)} MB`;
}

export function uploadPercent(loaded: number, total: number): number {
  if (total <= 0) return 0;
  return Math.min(100, Math.max(0, Math.round((loaded * 100) / total)));
}

/** Fayl chegaradan oshadimi (chegara noma'lum bo'lsa — yo'q, server o'zi tekshiradi). */
export function exceedsLimit(size: number, maxBytes: number | null | undefined): boolean {
  return !!maxBytes && maxBytes > 0 && size > maxBytes;
}

// ─── XMLHttpRequest → Response ────────────────────────────────────────────────

type ProgressLike = { loaded: number; total: number; lengthComputable: boolean };

/** Testlarda soxta obyekt beriladi; brauzerda — haqiqiy XMLHttpRequest. */
export type XhrLike = {
  open(method: string, url: string): void;
  setRequestHeader(name: string, value: string): void;
  send(body?: Document | XMLHttpRequestBodyInit | null): void;
  abort(): void;
  getAllResponseHeaders(): string;
  readonly status: number;
  readonly statusText: string;
  readonly responseText: string;
  withCredentials: boolean;
  upload: {
    onprogress: ((e: ProgressLike) => void) | null;
    onload: (() => void) | null;
  };
  onload: (() => void) | null;
  onerror: (() => void) | null;
  onabort: (() => void) | null;
};

export type SendHooks = {
  onUploadProgress?: (loaded: number, total: number) => void;
  /** Fayl serverga to'liq yuborildi — endi javob kutilmoqda. */
  onUploadSent?: () => void;
  /** Shuncha ms davomida yuklash bir bayt ham siljimasa — aloqa uzilgan deb hisoblanadi. */
  stallMs?: number;
  /** Fayl to'liq yuborilgach javobni kutish chegarasi (ms). */
  responseMs?: number;
  createXhr?: () => XhrLike;
};

const NULL_BODY_STATUSES = new Set([101, 204, 205, 304]);

function parseHeaders(raw: string): Headers {
  const headers = new Headers();
  for (const line of raw.trim().split(/[\r\n]+/)) {
    const idx = line.indexOf(":");
    if (idx <= 0) continue;
    try {
      headers.append(line.slice(0, idx).trim(), line.slice(idx + 1).trim());
    } catch {
      /* yaroqsiz sarlavha — tashlab ketiladi */
    }
  }
  return headers;
}

function toResponse(xhr: XhrLike): Response {
  const status = xhr.status;
  // 0 — brauzer javobni bermadi (tarmoq); Response 200–599 dan boshqasini qabul qilmaydi
  if (status < 200 || status > 599) throw new UploadNetworkError(true, false);
  const body = NULL_BODY_STATUSES.has(status) ? null : xhr.responseText;
  return new Response(body, {
    status,
    statusText: xhr.statusText,
    headers: parseHeaders(xhr.getAllResponseHeaders()),
  });
}

/** `fetch(input, init)` o'rnida: POST + FormData yuborish, progress va stall nazorati bilan. */
export function sendWithXhr(
  input: string,
  init: RequestInit = {},
  hooks: SendHooks = {},
): Promise<Response> {
  return new Promise<Response>((resolve, reject) => {
    const signal = init.signal ?? undefined;
    if (signal?.aborted) {
      reject(abortError());
      return;
    }
    const xhr = hooks.createXhr ? hooks.createXhr() : (new XMLHttpRequest() as XhrLike);
    let sent = false;
    let settled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    const onAbortSignal = () => {
      finish(() => reject(abortError()));
      xhr.abort();
    };
    const finish = (settle: () => void) => {
      if (settled) return;
      settled = true;
      if (timer !== undefined) clearTimeout(timer);
      signal?.removeEventListener("abort", onAbortSignal);
      settle();
    };
    const arm = (ms: number | undefined) => {
      if (timer !== undefined) clearTimeout(timer);
      timer = undefined;
      if (!ms) return;
      timer = setTimeout(() => {
        finish(() => reject(new UploadNetworkError(sent, true)));
        xhr.abort();
      }, ms);
    };

    signal?.addEventListener("abort", onAbortSignal, { once: true });
    xhr.open(init.method ?? "GET", input);
    xhr.withCredentials = init.credentials === "include";
    new Headers(init.headers).forEach((value, name) => xhr.setRequestHeader(name, value));
    xhr.upload.onprogress = (e) => {
      if (sent) return;
      arm(hooks.stallMs);
      if (e.lengthComputable) hooks.onUploadProgress?.(e.loaded, e.total);
    };
    xhr.upload.onload = () => {
      sent = true;
      arm(hooks.responseMs);
      hooks.onUploadSent?.();
    };
    xhr.onload = () =>
      finish(() => {
        try {
          resolve(toResponse(xhr));
        } catch (e) {
          reject(e);
        }
      });
    xhr.onerror = () => finish(() => reject(new UploadNetworkError(sent, false)));
    xhr.onabort = () => finish(() => reject(abortError()));
    arm(hooks.stallMs);
    xhr.send((init.body as XMLHttpRequestBodyInit | null | undefined) ?? null);
  });
}

// ─── Qayta urinish ────────────────────────────────────────────────────────────

export function abortableSleep(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise<void>((resolve, reject) => {
    if (signal?.aborted) {
      reject(abortError());
      return;
    }
    const onAbort = () => {
      clearTimeout(timer);
      reject(abortError());
    };
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

export type RetryOptions = {
  /** Qo'shimcha urinishlar soni (standart 2 — jami 3 marta). */
  retries?: number;
  /** Qayta urinishdan oldin kutish (ms): [2-urinishdan oldin, 3-urinishdan oldin, ...]. */
  delaysMs?: readonly number[];
  signal?: AbortSignal;
  /** Qayta urinish boshlanishidan oldin (kutish paytida ko'rsatish uchun). */
  onRetry?: (nextAttempt: number, maxAttempts: number) => void;
  sleep?: (ms: number, signal?: AbortSignal) => Promise<void>;
};

export const DEFAULT_RETRY_DELAYS_MS: readonly number[] = [2_000, 5_000];

/** Faqat fayl to'liq yuborilmay qolgan tarmoq uzilishida qayta urinadi. */
export function isRetryableUploadError(e: unknown): boolean {
  return e instanceof UploadNetworkError && !e.sent;
}

export async function runWithRetry<T>(
  attemptFn: (attempt: number) => Promise<T>,
  opts: RetryOptions = {},
): Promise<T> {
  const maxAttempts = (opts.retries ?? 2) + 1;
  const sleep = opts.sleep ?? abortableSleep;
  const delays = opts.delaysMs ?? DEFAULT_RETRY_DELAYS_MS;
  for (let attempt = 1; ; attempt++) {
    try {
      return await attemptFn(attempt);
    } catch (e) {
      if (!isRetryableUploadError(e) || attempt >= maxAttempts || opts.signal?.aborted) throw e;
      opts.onRetry?.(attempt + 1, maxAttempts);
      await sleep(delays[attempt - 1] ?? delays[delays.length - 1] ?? 0, opts.signal);
    }
  }
}
