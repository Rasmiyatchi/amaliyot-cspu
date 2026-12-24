import assert from "node:assert/strict";
import { test } from "node:test";

const {
  bannerVariant,
  countdownText,
  daysUntilNewYear,
  hasNewYearExtras,
  hasWinteryExtras,
  particleCount,
  resolveSeasonalDecor,
  seasonalRoleOf,
  sledLeft,
} = await import("../src/lib/seasonal-decor.ts");

const CFG = {
  active: true,
  theme: "newyear",
  scope: "page",
  motion: "full",
  roles: ["student", "supervisor", "admin"],
  student_extended: true,
  user_opt_out: true,
  end: null,
};

const resolve = (over = {}, input = {}) =>
  resolveSeasonalDecor({
    cfg: { ...CFG, ...over },
    role: "student",
    optOut: false,
    reducedMotion: false,
    ...input,
  });

test("nofaol yoki sozlamasiz — bezak yo'q", () => {
  assert.equal(resolve({ active: false }), null);
  assert.equal(
    resolveSeasonalDecor({ cfg: null, role: "student", optOut: false, reducedMotion: false }),
    null,
  );
  assert.equal(
    resolveSeasonalDecor({ cfg: undefined, role: "admin", optOut: false, reducedMotion: false }),
    null,
  );
  assert.equal(resolve({}, { role: null }), null);
});

test("rol × roles ro'yxati", () => {
  const roles = ["student", "supervisor", "admin"];
  const lists = [[], ["student"], ["supervisor"], ["admin"], ["student", "admin"], roles];
  for (const list of lists) {
    for (const role of roles) {
      const got = resolve({ roles: list }, { role });
      assert.equal(got !== null, list.includes(role), `${role} ∈ [${list}]`);
    }
  }
});

test("foydalanuvchi o'chirgan bo'lsa — faqat admin ruxsat bergan holatda hisobga olinadi", () => {
  assert.equal(resolve({ user_opt_out: true }, { optOut: true }), null);
  assert.notEqual(resolve({ user_opt_out: true }, { optOut: false }), null);
  assert.notEqual(resolve({ user_opt_out: false }, { optOut: true }), null);
  assert.notEqual(resolve({ user_opt_out: false }, { optOut: false }), null);
});

test("reduced motion → animatsiya o'chiq; aks holda sozlama", () => {
  assert.equal(resolve({ motion: "full" }, { reducedMotion: true }).motion, "off");
  assert.equal(resolve({ motion: "light" }, { reducedMotion: true }).motion, "off");
  assert.equal(resolve({ motion: "light" }).motion, "light");
  assert.equal(resolve({ motion: "off" }).motion, "off");
  assert.equal(resolve({ motion: "noma'lum" }).motion, "full");
});

test("extended — faqat talaba + student_extended + page", () => {
  assert.equal(resolve().extended, true);
  assert.equal(resolve({ student_extended: false }).extended, false);
  assert.equal(resolve({ scope: "banner" }).extended, false);
  assert.equal(resolve({}, { role: "supervisor" }).extended, false);
  assert.equal(resolve({}, { role: "admin" }).extended, false);
  assert.deepEqual(resolve(), { theme: "newyear", scope: "page", motion: "full", extended: true });
});

test("noma'lum yoki «plain» mavzu — himoya uchun bezak yo'q", () => {
  assert.equal(resolve({ theme: "plain" }), null);
  assert.equal(resolve({ theme: "spring" }), null);
  for (const theme of ["night", "newyear", "rain", "cloudy", "frost"]) {
    assert.equal(resolve({ theme }).theme, theme);
  }
});

test("qishki va Yangi yil elementlari", () => {
  assert.equal(hasWinteryExtras(resolve({ theme: "frost" })), true);
  assert.equal(hasWinteryExtras(resolve({ theme: "night" })), true);
  assert.equal(hasWinteryExtras(resolve({ theme: "rain" })), false);
  assert.equal(hasWinteryExtras(resolve({ theme: "cloudy" })), false);
  assert.equal(hasNewYearExtras(resolve({ theme: "newyear" })), true);
  assert.equal(hasNewYearExtras(resolve({ theme: "frost" })), false);
  assert.equal(hasNewYearExtras(resolve({ scope: "banner" })), false);
  assert.equal(hasWinteryExtras(null), false);
});

test("super admin — admin paneli", () => {
  assert.equal(seasonalRoleOf("super_admin"), "admin");
  assert.equal(seasonalRoleOf("admin"), "admin");
  assert.equal(seasonalRoleOf("supervisor"), "supervisor");
  assert.equal(seasonalRoleOf("student"), "student");
  assert.equal(seasonalRoleOf(undefined), null);
});

// Toshkent vaqti (UTC+5): 05:00 Toshkent = 00:00 UTC
const tashkent = (iso, time = "12:00") => new Date(`${iso}T${time}:00+05:00`);

test("countdownText — sanoq va tabrik", () => {
  assert.equal(countdownText(tashkent("2026-12-20"), true), "12 kun qoldi");
  assert.equal(countdownText(tashkent("2026-12-20"), false), "Yangi yilga 12 kun qoldi");
  assert.equal(countdownText(tashkent("2026-12-31"), true), "1 kun qoldi");
  assert.equal(countdownText(tashkent("2027-01-01"), false), "Yangi yil muborak!");
  assert.equal(countdownText(tashkent("2027-01-01"), true), "Muborak!");
  assert.equal(countdownText(tashkent("2027-01-10"), true), "Muborak!");
  assert.equal(countdownText(tashkent("2027-01-11"), true), "355 kun qoldi");
  assert.equal(daysUntilNewYear(tashkent("2028-01-11")), 356); // 2028 — kabisa yili
});

test("countdownText — Toshkent yarim tuni chegarasi", () => {
  // 31-dekabr 23:59 Toshkent (18:59 UTC) — hali 1 kun; 00:01 (19:01 UTC) — tabrik
  assert.equal(countdownText(new Date("2026-12-31T18:59:00Z"), true), "1 kun qoldi");
  assert.equal(countdownText(new Date("2026-12-31T19:01:00Z"), true), "Muborak!");
  // 10-yanvar 23:59 Toshkent — tabrik; 11-yanvar 00:01 — sanoq
  assert.equal(countdownText(new Date("2027-01-10T18:59:00Z"), true), "Muborak!");
  assert.equal(countdownText(new Date("2027-01-10T19:01:00Z"), true), "355 kun qoldi");
  // UTC bo'yicha hali 19-dekabr, Toshkentda 20-dekabr
  assert.equal(countdownText(new Date("2026-12-19T19:30:00Z"), true), "12 kun qoldi");
});

test("countdownText — tarjima matnlari", () => {
  const labels = {
    greeting: "G",
    greetingShort: "g",
    days: (n) => `D${n}`,
    daysShort: (n) => `d${n}`,
  };
  assert.equal(countdownText(tashkent("2026-12-20"), false, labels), "D12");
  assert.equal(countdownText(tashkent("2027-01-02"), true, labels), "g");
});

test("sledLeft — 0–100 ga cheklanadi, 8% dan kam bo'lsa boshida", () => {
  assert.equal(sledLeft(-5), 8);
  assert.equal(sledLeft(0), 8);
  assert.equal(sledLeft(7), 8);
  assert.equal(sledLeft(38), 38);
  assert.equal(sledLeft(100), 100);
  assert.equal(sledLeft(130), 100);
  assert.equal(sledLeft(Number.NaN), 8);
});

test("particleCount va banner varianti", () => {
  assert.equal(particleCount(46, "full"), 46);
  assert.equal(particleCount(46, "light"), 23);
  assert.equal(particleCount(9, "light"), 5);
  assert.equal(particleCount(46, "off"), 0);
  assert.equal(bannerVariant(896), "desk");
  assert.equal(bannerVariant(768), "desk");
  assert.equal(bannerVariant(720), "desk");
  assert.equal(bannerVariant(719), "phone");
  assert.equal(bannerVariant(366), "phone");
});
