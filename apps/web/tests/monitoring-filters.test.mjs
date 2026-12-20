import assert from "node:assert/strict";
import { test } from "node:test";

const {
  isSectionQueryEnabled,
  monitoringApiParams,
  pendingReviewsHref,
  pickMonitoringFilters,
  queueAgeRange,
  readMonitoringFilters,
  shiftIsoDate,
  writeMonitoringFilters,
} = await import("../src/lib/monitoring-filters.ts");

test("bo'lim ochilmaguncha so'rov yuborilmaydi", () => {
  for (const section of ["tasks", "supervisors", "objects"]) {
    assert.equal(isSectionQueryEnabled("overview", section), false);
    assert.equal(isSectionQueryEnabled("map", section), false);
    assert.equal(isSectionQueryEnabled(section, section), true);
  }
  assert.equal(isSectionQueryEnabled("tasks", "objects"), false);
});

test("filtrlar URL'dan o'qiladi va yoziladi, tab saqlanadi", () => {
  const sp = new URLSearchParams("tab=tasks&year=all&semester=winter&faculty=f1&type=");
  assert.deepEqual(readMonitoringFilters(sp), {
    year: "all",
    semester: undefined,
    faculty: "f1",
    type: undefined,
  });
  const next = writeMonitoringFilters(sp, { semester: "fall", faculty: undefined });
  assert.equal(next.get("tab"), "tasks");
  assert.equal(next.get("semester"), "fall");
  assert.equal(next.has("faculty"), false);
  assert.equal(sp.get("faculty"), "f1", "asl obyekt o'zgarmaydi");
  assert.equal(
    pickMonitoringFilters(new URLSearchParams("tab=x&page=2&year=y1&type=t1")).toString(),
    "year=y1&type=t1",
  );
});

test("API parametrlari", () => {
  assert.equal(
    monitoringApiParams({ year: "y1", semester: "spring", faculty: "f1", type: "t1" }).toString(),
    "academic_year_id=y1&semester=spring&faculty_id=f1&practice_type_id=t1",
  );
  assert.equal(
    monitoringApiParams({}, { page: 2, status: "overdue", q: "" }).toString(),
    "page=2&status=overdue",
  );
});

test("navbat yoshi → yuborilgan sana oralig'i", () => {
  assert.equal(shiftIsoDate("2026-03-01", 1), "2026-02-28");
  assert.equal(shiftIsoDate("2026-01-03", 3), "2025-12-31");
  assert.deepEqual(queueAgeRange("2026-12-20", 0, 3), { from: "2026-12-17", to: "2026-12-20" });
  assert.deepEqual(queueAgeRange("2026-12-20", 4, 7), { from: "2026-12-13", to: "2026-12-16" });
  assert.deepEqual(queueAgeRange("2026-12-20", 15, null), { to: "2026-12-05" });
});

test("«Baholanmagan ishlar» havolasi monitoring qamrovida", () => {
  const href = pendingReviewsHref(
    { semester: "fall", faculty: "f1", type: "t1" },
    { kind: "journals", activeYearId: "y-active", from: "2026-12-01", to: "2026-12-05" },
  );
  const url = new URL(href, "http://x");
  assert.equal(url.pathname, "/admin/pending-reviews");
  assert.deepEqual(Object.fromEntries(url.searchParams), {
    kind: "journals",
    scope: "active_completed",
    sort: "oldest",
    year: "y-active",
    semester: "fall",
    faculty: "f1",
    type: "t1",
    from: "2026-12-01",
    to: "2026-12-05",
  });
  // «Barcha yillar» — yil berilmaydi; fakultet admini — fakultet berilmaydi
  const all = new URL(
    pendingReviewsHref(
      { year: "all", faculty: "f1" },
      { kind: "tasks", activeYearId: "y", facultyLocked: true },
    ),
    "http://x",
  );
  assert.equal(all.searchParams.has("year"), false);
  assert.equal(all.searchParams.has("faculty"), false);
  // Aniq tanlangan yil faol yildan ustun
  const chosen = new URL(
    pendingReviewsHref({ year: "y2" }, { kind: "tasks", activeYearId: "y" }),
    "http://x",
  );
  assert.equal(chosen.searchParams.get("year"), "y2");
});

test("tekshirish vaqti soat yoki kunda", async () => {
  const { reviewDurationParts } = await import("../src/lib/monitoring-filters.ts");
  assert.deepEqual(reviewDurationParts(5.25), { n: 5.3, unit: "hours" });
  assert.deepEqual(reviewDurationParts(23.9), { n: 23.9, unit: "hours" });
  assert.deepEqual(reviewDurationParts(48), { n: 2, unit: "days" });
  assert.deepEqual(reviewDurationParts(60), { n: 2.5, unit: "days" });
});

test("obyektlar katalogi va shartnomalar havolalari", async () => {
  const { objectsCatalogHref, contractsHref, isOrganizationIssue } =
    await import("../src/lib/monitoring-filters.ts");
  assert.equal(objectsCatalogHref(), "/admin/objects");
  assert.equal(objectsCatalogHref({ tab: "areas" }), "/admin/objects?tab=areas");
  assert.equal(objectsCatalogHref({ tab: "organizations" }), "/admin/objects");
  const fix = new URL(objectsCatalogHref({ issue: "no_geo" }), "http://x");
  assert.equal(fix.pathname, "/admin/objects");
  assert.equal(fix.searchParams.get("issue"), "no_geo");
  const named = new URL(objectsCatalogHref({ search: "48-maktab & bog'cha" }), "http://x");
  assert.equal(named.searchParams.get("search"), "48-maktab & bog'cha");
  const contract = new URL(contractsHref("CHDPU-4+2/2026"), "http://x");
  assert.equal(contract.pathname, "/admin/contracts");
  assert.equal(contract.searchParams.get("tab"), "official");
  assert.equal(contract.searchParams.get("search"), "CHDPU-4+2/2026");
  assert.equal(isOrganizationIssue("duplicates"), true);
  assert.equal(isOrganizationIssue("boshqa"), false);
  assert.equal(isOrganizationIssue(null), false);
});
