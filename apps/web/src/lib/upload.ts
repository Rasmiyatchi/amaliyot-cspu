import { useCallback, useEffect, useRef, useState } from "react";

import i18n from "@/i18n";
import { authFetch, readErrorDetail } from "@/lib/api";
import { usePublicSettings } from "@/lib/api/system-settings";
import {
  DEFAULT_RETRY_DELAYS_MS,
  UploadError,
  UploadNetworkError,
  formatFileSize,
  isAbortError,
  runWithRetry,
  sendWithXhr,
  uploadPercent,
  type UploadProgress,
} from "@/lib/upload-core";

export { UploadError, formatFileSize, type UploadProgress } from "@/lib/upload-core";

/**
 * Barcha fayl yuklash joylari uchun bitta yo'l (2026-12-20): hajmni oldindan tekshirish,
 * jarayon (progress), «Bekor qilish», aloqa uzilsa 2 martagacha qayta urinish va aniq xabar.
 * Token, 401 → refresh va 423 (kirish cheklangan) — `authFetch` orqali.
 */

/** Shuncha vaqt bir bayt ham ketmasa — aloqa uzilgan deb hisoblanadi (keyin qayta urinish). */
const STALL_MS = 45_000;
/** Fayl to'liq yuborilgach server javobini kutish chegarasi. */
const RESPONSE_MS = 120_000;
const RETRIES = 2;

/** Backend'dagi qat'iy chegaralar (sozlamadan emas) — shu yerda ham tekshiriladi. */
export const APPLICATION_SCAN_MAX_BYTES = 20 * 1024 * 1024; // practice_application.SCAN_MAX_BYTES
export const CONTRACT_SCAN_MAX_BYTES = 10 * 1024 * 1024; // contracts.MAX_SCAN_SIZE

export type UploadControl = {
  signal?: AbortSignal;
  onProgress?: (p: UploadProgress) => void;
  /** Chegara (bayt); oshsa fayl yuborilmaydi. Noma'lum — null (server o'zi tekshiradi). */
  maxBytes?: number | null;
};

export type UploadRequest = UploadControl & {
  url: string;
  file: File;
  /** Server sabab yozmagan xato uchun matn. */
  fallbackError: string;
};

function sizeError(file: File, maxBytes: number): UploadError {
  return new UploadError(
    "tooLarge",
    i18n.t("upload.tooLarge", { size: formatFileSize(file.size), max: formatFileSize(maxBytes) }),
  );
}

/** Faylni `multipart/form-data` (`file` maydoni) bilan POST qiladi; JSON javobni qaytaradi. */
export async function uploadFile<T>(req: UploadRequest): Promise<T> {
  const { file } = req;
  if (req.maxBytes && req.maxBytes > 0 && file.size > req.maxBytes) {
    throw sizeError(file, req.maxBytes);
  }
  const maxAttempts = RETRIES + 1;
  const report = (p: Omit<UploadProgress, "maxAttempts">) =>
    req.onProgress?.({ ...p, maxAttempts });

  let res: Response;
  try {
    res = await runWithRetry(
      (attempt) => {
        report({ loaded: 0, total: file.size, percent: 0, phase: "uploading", attempt });
        const body = new FormData();
        body.append("file", file);
        return authFetch(req.url, { method: "POST", body, signal: req.signal }, (input, init) =>
          sendWithXhr(input, init, {
            stallMs: STALL_MS,
            responseMs: RESPONSE_MS,
            onUploadProgress: (loaded, total) =>
              report({
                loaded,
                total,
                percent: uploadPercent(loaded, total),
                phase: "uploading",
                attempt,
              }),
            onUploadSent: () =>
              report({
                loaded: file.size,
                total: file.size,
                percent: 100,
                phase: "processing",
                attempt,
              }),
          }),
        );
      },
      {
        retries: RETRIES,
        delaysMs: DEFAULT_RETRY_DELAYS_MS,
        signal: req.signal,
        onRetry: (attempt) =>
          report({ loaded: 0, total: file.size, percent: 0, phase: "retrying", attempt }),
      },
    );
  } catch (e) {
    if (isAbortError(e) || req.signal?.aborted) {
      throw new UploadError("cancelled", i18n.t("upload.cancelled"));
    }
    if (e instanceof UploadNetworkError) {
      const key = e.sent ? "upload.noResponse" : "upload.connectionLost";
      throw new UploadError("network", i18n.t(key, { size: formatFileSize(file.size) }));
    }
    throw e;
  }

  if (!res.ok) {
    if (res.status === 413) {
      // Proksi (nginx) faylni API'ga yetkazmay rad etsa — JSON `detail` bo'lmaydi
      const fallback = i18n.t("upload.rejectedTooLarge", { size: formatFileSize(file.size) });
      throw new UploadError("tooLarge", await readErrorDetail(res, fallback));
    }
    throw new Error(await readErrorDetail(res, req.fallbackError));
  }
  return (await res.json()) as T;
}

export function isUploadCancelled(e: unknown): boolean {
  return e instanceof UploadError && e.kind === "cancelled";
}

/** Sozlamadagi umumiy chegara (bayt) — biriktirmalar, mustaqil fayllar, avatar. */
export function useUploadLimit(): number | null {
  const { data } = usePublicSettings();
  const mb = data?.max_file_size_mb;
  return mb && mb > 0 ? mb * 1024 * 1024 : null;
}

export type FileUploadState = {
  file: File;
  progress: UploadProgress | null;
};

/**
 * Bitta yuklash jarayonining holati (progress kartasi uchun) va «Bekor qilish».
 * Komponent yopilsa (unmount) yuklash ham to'xtatiladi.
 */
export function useFileUpload() {
  const [state, setState] = useState<FileUploadState | null>(null);
  const controllerRef = useRef<AbortController | null>(null);

  useEffect(() => () => controllerRef.current?.abort(), []);

  const run = useCallback(
    async <T>(file: File, task: (control: UploadControl) => Promise<T>): Promise<T> => {
      controllerRef.current?.abort();
      const controller = new AbortController();
      controllerRef.current = controller;
      setState({ file, progress: null });
      try {
        return await task({
          signal: controller.signal,
          onProgress: (progress) => {
            if (!controller.signal.aborted) setState({ file, progress });
          },
        });
      } finally {
        if (controllerRef.current === controller) {
          controllerRef.current = null;
          setState(null);
        }
      }
    },
    [],
  );

  const cancel = useCallback(() => controllerRef.current?.abort(), []);

  return { state, run, cancel, isUploading: state !== null };
}
