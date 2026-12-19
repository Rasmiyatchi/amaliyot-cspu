import { useQuery } from "@tanstack/react-query";

import i18n from "@/i18n";
import type { GradeSheetVerify } from "@/lib/api/types";

/** Ochiq qaydnoma tekshiruvi xatosi: `notFound` — hujjat yo'q; aks holda tarmoq/server xatosi. */
export class VerifyGradeSheetError extends Error {
  readonly notFound: boolean;

  constructor(message: string, notFound: boolean) {
    super(message);
    this.name = "VerifyGradeSheetError";
    this.notFound = notFound;
  }
}

// Baholash qaydnomasining ochiq QR tekshiruvi (TZ 2026-12-17, B) — auth talab qilinmaydi (ky'siz).
// Faqat 404 "hujjat topilmadi" deb hisoblanadi: server vaqtincha ishlamasa, tekshiruvchiga
// "hujjat soxta" degan noto'g'ri xulosa ko'rsatilmasligi kerak.
export function useVerifyGradeSheet(token: string | null) {
  return useQuery({
    queryKey: ["verify", "grade-sheet", token],
    enabled: !!token,
    retry: (failureCount, error) =>
      !(error instanceof VerifyGradeSheetError && error.notFound) && failureCount < 2,
    queryFn: async () => {
      let res: Response;
      try {
        res = await fetch(`/api/v1/verify/q/${encodeURIComponent(token ?? "")}`, {
          credentials: "omit",
        });
      } catch {
        throw new VerifyGradeSheetError(i18n.t("verify.checkFailed"), false);
      }
      if (res.status === 404) {
        throw new VerifyGradeSheetError(i18n.t("verifyGradeSheet.notFoundTitle"), true);
      }
      if (!res.ok) {
        throw new VerifyGradeSheetError(i18n.t("verify.checkFailed"), false);
      }
      return (await res.json()) as GradeSheetVerify;
    },
  });
}
