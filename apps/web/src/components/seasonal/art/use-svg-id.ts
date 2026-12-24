import { useId } from "react";

/** SVG gradient `id` — `url(#…)` da xavfsiz bo'lishi uchun faqat harf/raqam, har chizmada noyob. */
export function useSvgId(prefix: string): string {
  return `${prefix}${useId().replace(/[^a-zA-Z0-9_-]/g, "")}`;
}
