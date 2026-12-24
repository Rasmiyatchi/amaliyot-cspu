import assert from "node:assert/strict";
import { test } from "node:test";

const { ALL_STATUSES, SECOND_OTM, statusFilterFromParams, statusFilterPatch, statusFilterValue } =
  await import("../src/components/admin/students/status-filter.ts");

test("«O'qiyapti» — faqat amaliyotga tegishlilar (2-OTM emas)", () => {
  assert.deepEqual(statusFilterPatch("studying"), { status: "studying", practice_exempt: false });
});

test("«2-OTM» — status bo'yicha cheklanmaydi", () => {
  assert.deepEqual(statusFilterPatch(SECOND_OTM), { status: undefined, practice_exempt: true });
});

test("boshqa statuslar va «barchasi» 2-OTM filtrini tozalaydi", () => {
  assert.deepEqual(statusFilterPatch("expelled"), {
    status: "expelled",
    practice_exempt: undefined,
  });
  assert.deepEqual(statusFilterPatch(ALL_STATUSES), {
    status: undefined,
    practice_exempt: undefined,
  });
});

test("filtr → Select qiymati", () => {
  assert.equal(statusFilterValue({}), ALL_STATUSES);
  assert.equal(statusFilterValue({ status: "studying", practice_exempt: false }), "studying");
  assert.equal(statusFilterValue({ practice_exempt: true }), SECOND_OTM);
  assert.equal(statusFilterValue({ status: "graduated" }), "graduated");
  // Teskari moslik: tanlov → filtr → yana o'sha tanlov
  for (const v of [
    "studying",
    "graduated",
    "expelled",
    "academic_leave",
    SECOND_OTM,
    ALL_STATUSES,
  ]) {
    assert.equal(statusFilterValue(statusFilterPatch(v)), v);
  }
});

test("URL parametrlari (dashboard havolasi)", () => {
  const p = new URLSearchParams("has_assignment=false&status=studying&practice_exempt=false");
  assert.deepEqual(statusFilterFromParams(p), { status: "studying", practice_exempt: false });
  assert.deepEqual(statusFilterFromParams(new URLSearchParams("practice_exempt=true")), {
    status: undefined,
    practice_exempt: true,
  });
  // Noma'lum qiymatlar e'tiborsiz
  assert.deepEqual(statusFilterFromParams(new URLSearchParams("status=hacker&practice_exempt=1")), {
    status: undefined,
    practice_exempt: undefined,
  });
});
