/**
 * Matndagi havolalarni ajratish (2026-11-27, ommaviy xabarlar): `https://…`, `http://…` va
 * `www.…`. Faqat http/https — `javascript:` va boshqa sxemalar hech qachon link bo'lmaydi.
 * Oxiridagi tinish belgilari (nuqta, vergul, qavs…) linkka qo'shilmaydi.
 *
 * Importsiz sof funksiya — node testlari to'g'ridan-to'g'ri yuklaydi.
 */

export type TextPart =
  | { type: "text"; value: string }
  | { type: "link"; value: string; href: string };

const URL_RE = /(?:https?:\/\/|www\.)[^\s<>"'`]+/gi;
/** Oxirida tursa linkka kirmaydigan belgilar (gap oxiri, qo'shtirnoq) */
const TRAILING = ".,;:!?'\"»”’…";

function count(s: string, ch: string): number {
  let n = 0;
  for (const c of s) if (c === ch) n += 1;
  return n;
}

/** Oxiridagi tinish belgilarini va juftsiz yopuvchi qavslarni kesadi. */
function trimTrailing(raw: string): string {
  let s = raw;
  for (;;) {
    const last = s.at(-1);
    if (!last) return s;
    if (TRAILING.includes(last)) {
      s = s.slice(0, -1);
      continue;
    }
    if (last === ")" && count(s, ")") > count(s, "(")) {
      s = s.slice(0, -1);
      continue;
    }
    if (last === "]" && count(s, "]") > count(s, "[")) {
      s = s.slice(0, -1);
      continue;
    }
    return s;
  }
}

function toHref(value: string): string | null {
  const href = /^www\./i.test(value) ? `https://${value}` : value;
  try {
    const url = new URL(href);
    if (url.protocol !== "http:" && url.protocol !== "https:") return null;
    // "https://" yoki "www." o'zi — domen bo'lishi shart
    if (!url.hostname || !url.hostname.includes(".")) return null;
    return url.href;
  } catch {
    return null;
  }
}

export function splitLinks(text: string): TextPart[] {
  const parts: TextPart[] = [];
  let cursor = 0;
  const pushText = (value: string) => {
    if (!value) return;
    const prev = parts.at(-1);
    if (prev?.type === "text") prev.value += value;
    else parts.push({ type: "text", value });
  };
  for (const m of text.matchAll(URL_RE)) {
    const start = m.index ?? 0;
    // So'z ichidagi "…www." (masalan "abcwww.x") link emas
    if (start > 0 && /[\p{L}\p{N}_]/u.test(text[start - 1] ?? "")) continue;
    const value = trimTrailing(m[0]);
    const href = value ? toHref(value) : null;
    if (!href) continue;
    pushText(text.slice(cursor, start));
    parts.push({ type: "link", value, href });
    cursor = start + value.length;
  }
  pushText(text.slice(cursor));
  return parts;
}
