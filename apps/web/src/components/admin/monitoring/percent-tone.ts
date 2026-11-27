/** Jarayon (davomat) foizi rangi: 60% dan past — xavfli, 60–79 — ogohlantirish, 80+ — yaxshi. */
export function percentTone(p: number | null | undefined): string {
  if (p === null || p === undefined) return "text-muted-foreground";
  if (p < 60) return "text-destructive";
  if (p < 80) return "text-amber-600 dark:text-amber-400";
  return "text-success";
}
