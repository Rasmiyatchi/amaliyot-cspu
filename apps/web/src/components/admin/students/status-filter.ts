import type { StudentFilters } from "@/lib/api/students";
import type { StudentStatus } from "@/lib/api/types";

/** Select'dagi «barchasi» qiymati (Radix Select bo'sh satrni qabul qilmaydi). */
export const ALL_STATUSES = "__all__";
/** «2-OTM» — status emas, alohida belgi (practice_exempt); filtrda 5-band sifatida. */
export const SECOND_OTM = "second_otm";

export type StatusFilterValue = StudentStatus | typeof SECOND_OTM;

type StatusPatch = Pick<StudentFilters, "status" | "practice_exempt">;

/**
 * Status tanlovi → filtr: «O'qiyapti» — amaliyotga tegishlilar (o'qiyapti va 2-OTM emas),
 * «2-OTM» — belgilanganlar (status bo'yicha cheklanmaydi), qolganlari — faqat status.
 */
export function statusFilterPatch(value: string): StatusPatch {
  if (value === SECOND_OTM) return { status: undefined, practice_exempt: true };
  if (value === "studying") return { status: "studying", practice_exempt: false };
  if (value === ALL_STATUSES) return { status: undefined, practice_exempt: undefined };
  return { status: value as StudentStatus, practice_exempt: undefined };
}

/** Filtr → Select qiymati (teskari moslik). */
export function statusFilterValue(filters: StudentFilters): string {
  if (filters.practice_exempt === true) return SECOND_OTM;
  return filters.status ?? ALL_STATUSES;
}

const STATUSES: readonly string[] = ["studying", "graduated", "expelled", "academic_leave"];

/**
 * URL (`?status=studying&practice_exempt=false`, dashboard havolalari) → filtr qismi.
 * Noma'lum qiymatlar e'tiborsiz qoldiriladi.
 */
export function statusFilterFromParams(params: URLSearchParams): StatusPatch {
  const status = params.get("status");
  const exempt = params.get("practice_exempt");
  return {
    status: status && STATUSES.includes(status) ? (status as StudentStatus) : undefined,
    practice_exempt: exempt === "true" ? true : exempt === "false" ? false : undefined,
  };
}
