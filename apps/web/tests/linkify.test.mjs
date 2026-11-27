import assert from "node:assert/strict";
import { test } from "node:test";

const { splitLinks } = await import("../src/lib/linkify.ts");

const links = (text) => splitLinks(text).filter((p) => p.type === "link");
const join = (text) =>
  splitLinks(text)
    .map((p) => p.value)
    .join("");

test("https, http va www havolalar topiladi", () => {
  const text = "Ariza: https://forms.gle/AbC123 va http://cspu.uz/news?id=5 hamda www.cspu.uz";
  assert.deepEqual(
    links(text).map((p) => [p.value, p.href]),
    [
      ["https://forms.gle/AbC123", "https://forms.gle/AbC123"],
      ["http://cspu.uz/news?id=5", "http://cspu.uz/news?id=5"],
      ["www.cspu.uz", "https://www.cspu.uz/"],
    ],
  );
});

test("matn yo'qolmaydi va tartib saqlanadi", () => {
  const text = "Salom!\nHavola: https://t.me/chdpu. Rahmat (https://cspu.uz/a) — tugadi";
  assert.equal(join(text), text);
  assert.deepEqual(
    links(text).map((p) => p.value),
    ["https://t.me/chdpu", "https://cspu.uz/a"],
  );
});

test("oxiridagi tinish belgilari linkka kirmaydi, ichki qavs saqlanadi", () => {
  assert.equal(links("Qarang: https://x.uz/a, keyin")[0].value, "https://x.uz/a");
  assert.equal(links("«https://x.uz/a»")[0].value, "https://x.uz/a");
  assert.equal(
    links("https://en.wikipedia.org/wiki/Foo_(bar)")[0].value,
    "https://en.wikipedia.org/wiki/Foo_(bar)",
  );
});

test("xavfli va noto'g'ri sxemalar link bo'lmaydi", () => {
  for (const text of [
    "javascript:alert(1)",
    "data:text/html,<b>x</b>",
    "ftp://x.uz/file",
    "https://",
    "www.",
    "abcwww.example.com",
    "oddiy matn, havolasiz",
  ]) {
    assert.deepEqual(links(text), [], text);
    assert.equal(join(text), text);
  }
});

test("bo'sh matn", () => {
  assert.deepEqual(splitLinks(""), []);
});
