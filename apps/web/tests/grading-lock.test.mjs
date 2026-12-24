import assert from "node:assert/strict";
import { test } from "node:test";

const { DEADLINE_SOON_DAYS, daysBetween, soonDeadlines, supervisorLock } = await import(
  "../src/lib/grading-lock.ts"
);

test("kunlar farqi", () => {
  assert.equal(daysBetween("2027-01-28", "2027-01-30"), 2);
  assert.equal(daysBetween("2027-01-30", "2027-01-30"), 0);
  assert.equal(daysBetween("2027-01-31", "2027-01-30"), -1);
  assert.equal(daysBetween("2026-12-31", "2027-01-01"), 1);
  assert.equal(daysBetween("2027-03-26", "2027-03-29"), 3); // yozgi vaqt o'tishi ta'sir qilmaydi
});

test("sozlama o'chiq — qulf yo'q", () => {
  const lock = supervisorLock({}, "2027-01-10");
  assert.deepEqual(lock, { locked: false, reason: null, deadline: null, daysLeft: null, soon: false });
  assert.equal(supervisorLock(undefined, "2027-01-10").locked, false);
});

test("muddat kuni ham ochiq, ertasi yopiq", () => {
  const info = { grading_deadline: "2027-01-30", grading_deadline_passed: false };
  const sameDay = supervisorLock(info, "2027-01-30");
  assert.equal(sameDay.locked, false);
  assert.equal(sameDay.daysLeft, 0);
  assert.equal(sameDay.soon, true);
  const next = supervisorLock(info, "2027-01-31");
  assert.equal(next.locked, true);
  assert.equal(next.reason, "deadline");
  assert.equal(next.soon, false);
});

test("server 'o'tgan' desa — yopiq", () => {
  const lock = supervisorLock(
    { grading_deadline: "2027-01-30", grading_deadline_passed: true },
    "2027-01-20",
  );
  assert.equal(lock.reason, "deadline");
});

test("kirish cheklovi ustun", () => {
  const lock = supervisorLock(
    { grading_deadline: "2027-01-30", grading_deadline_passed: true, student_restricted: true },
    "2027-02-10",
  );
  assert.equal(lock.reason, "restricted");
  assert.equal(supervisorLock({ student_restricted: true }, "2027-01-01").locked, true);
});

test("muddat yaqinligi", () => {
  const far = supervisorLock({ grading_deadline: "2027-01-30" }, "2027-01-20");
  assert.equal(far.soon, false);
  const near = supervisorLock(
    { grading_deadline: "2027-01-30" },
    `2027-01-${30 - DEADLINE_SOON_DAYS}`,
  );
  assert.equal(near.soon, true);
});

test("muddati yaqinlar soni — yopilgan va cheklanganlar hisobga kirmaydi", () => {
  const today = "2027-01-28";
  const result = soonDeadlines(
    [
      { grading_deadline: "2027-01-30" },
      { grading_deadline: "2027-01-29" },
      { grading_deadline: "2027-01-29", student_restricted: true },
      { grading_deadline: "2027-01-27" },
      { grading_deadline: "2027-02-20" },
      {},
    ],
    today,
  );
  assert.deepEqual(result, { count: 2, nearest: "2027-01-29" });
});
