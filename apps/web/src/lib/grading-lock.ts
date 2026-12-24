/**
 * Amaliyot rahbari baholash qulfi (2026-12-23) — sahifa uchun sof mantiq (alias'larsiz, node
 * testlarida tekshiriladi: tests/grading-lock.test.mjs).
 *
 * Server ikki sabab bilan rahbarga baholashni yopadi: talabaning kirishi cheklangan yoki
 * baholash muddati o'tgan. Bu yerda faqat tugmalarni yopish va izoh ko'rsatish uchun holat
 * chiqariladi — asl tekshiruv serverda.
 */

export type GradingLockInfo = {
  grading_deadline?: string | null;
  grading_deadline_passed?: boolean;
  student_restricted?: boolean;
};

export type SupervisorLockReason = "restricted" | "deadline";

export type SupervisorLock = {
  locked: boolean;
  reason: SupervisorLockReason | null;
  /** YYYY-MM-DD yoki null (sozlama o'chiq) */
  deadline: string | null;
  /** Muddatgacha qolgan kun (bugun muddat kuni bo'lsa 0); muddat yo'q bo'lsa null */
  daysLeft: number | null;
  /** Muddat yaqin (≤ DEADLINE_SOON_DAYS kun qoldi) va hali yopilmagan */
  soon: boolean;
};

/** Muddat yaqinlashganda rahbarga ogohlantirish chegarasi (kun) */
export const DEADLINE_SOON_DAYS = 3;

const DAY_MS = 86_400_000;

/** Ikki YYYY-MM-DD sana orasidagi kunlar (to − from), vaqt mintaqasidan qat'i nazar. */
export function daysBetween(from: string, to: string): number {
  const a = Date.UTC(+from.slice(0, 4), +from.slice(5, 7) - 1, +from.slice(8, 10));
  const b = Date.UTC(+to.slice(0, 4), +to.slice(5, 7) - 1, +to.slice(8, 10));
  return Math.round((b - a) / DAY_MS);
}

export function supervisorLock(info: GradingLockInfo | null | undefined, today: string): SupervisorLock {
  const deadline = info?.grading_deadline ?? null;
  const daysLeft = deadline ? daysBetween(today, deadline) : null;
  // Server hisobi asosiy; sahifa uzoq ochiq qolsa ham bugungi sana bilan solishtiriladi
  const passed = Boolean(info?.grading_deadline_passed) || (daysLeft !== null && daysLeft < 0);
  const restricted = Boolean(info?.student_restricted);
  const reason: SupervisorLockReason | null = restricted ? "restricted" : passed ? "deadline" : null;
  return {
    locked: reason !== null,
    reason,
    deadline,
    daysLeft,
    soon: !passed && daysLeft !== null && daysLeft <= DEADLINE_SOON_DAYS,
  };
}

/** Muddati yaqin (yopilmagan, cheklanmagan) talabalar soni va eng yaqin muddat. */
export function soonDeadlines(
  items: readonly GradingLockInfo[],
  today: string,
): { count: number; nearest: string | null } {
  let count = 0;
  let nearest: string | null = null;
  for (const item of items) {
    const lock = supervisorLock(item, today);
    if (lock.locked || !lock.soon || !lock.deadline) continue;
    count += 1;
    if (nearest === null || lock.deadline < nearest) nearest = lock.deadline;
  }
  return { count, nearest };
}
