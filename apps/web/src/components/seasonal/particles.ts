/**
 * Zarralar — namunadagi oraliqlarda, lekin urug'li (seeded) tasodif bilan: har render bir xil
 * natija beradi (sakrash yo'q), har sahifa yuklanishida ham bir xil.
 */

export function seeded(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const pick = <T>(rnd: () => number, list: readonly T[]): T =>
  list[Math.floor(rnd() * list.length)] as T;
const between = (rnd: () => number, min: number, max: number): number => min + (max - min) * rnd();
const fixed = (n: number, digits = 1): number => Number(n.toFixed(digits));

export type Snowflake = {
  left: number;
  size: number;
  alpha: number;
  duration: number;
  delay: number;
  alt: boolean;
};

/** Banner qori: 7–13 s, o'lchami 2–5 px. */
export function makeSnow(count: number, seed: number): Snowflake[] {
  const rnd = seeded(seed);
  return Array.from({ length: count }, (_, i) => ({
    left: fixed(between(rnd, 0, 100)),
    size: pick(rnd, [2, 2.5, 2.5, 3, 3, 3, 4, 4, 5]),
    alpha: pick(rnd, [0.55, 0.7, 0.85, 1]),
    duration: fixed(between(rnd, 7, 13)),
    delay: -fixed(between(rnd, 0, 13)),
    alt: i % 2 === 1,
  }));
}

export type Star = { left: number; top: number; size: number; duration: number; delay: number };

export function makeStars(count: number, seed: number): Star[] {
  const rnd = seeded(seed);
  return Array.from({ length: count }, () => ({
    left: fixed(between(rnd, 2, 96)),
    top: fixed(between(rnd, 6, 78)),
    size: pick(rnd, [1.5, 2, 2, 2.5, 3]),
    duration: fixed(between(rnd, 2.5, 4)),
    delay: -fixed(between(rnd, 0, 4)),
  }));
}

export type Sparkle = {
  left: number;
  top: number;
  size: number;
  duration: number;
  delay: number;
  color: string;
};

export function makeSparkles(count: number, seed: number): Sparkle[] {
  const rnd = seeded(seed);
  return Array.from({ length: count }, () => ({
    left: fixed(between(rnd, 12, 80)),
    top: fixed(between(rnd, 28, 80)),
    size: pick(rnd, [8, 10, 12, 14]),
    duration: fixed(between(rnd, 2.6, 3.9)),
    delay: -fixed(between(rnd, 0, 3.9)),
    color: pick(rnd, ["#FFFFFF", "#FFFFFF", "#FBCFE8"]),
  }));
}

export type Raindrop = { left: number; height: number; duration: number; delay: number };

/** Qiya yomg'ir: 0.75–1.15 s (o'ngga og'gani uchun chapdan o'ngroqdan boshlanadi). */
export function makeRain(count: number, seed: number): Raindrop[] {
  const rnd = seeded(seed);
  return Array.from({ length: count }, () => ({
    left: fixed(between(rnd, -2, 112)),
    height: pick(rnd, [12, 14, 16, 18]),
    duration: fixed(between(rnd, 0.75, 1.15), 2),
    delay: -fixed(between(rnd, 0, 1.15), 2),
  }));
}

export type Ripple = { left: number; bottom: number; delay: number };

export function makeRipples(count: number, seed: number): Ripple[] {
  const rnd = seeded(seed);
  return Array.from({ length: count }, () => ({
    left: fixed(between(rnd, 8, 88)),
    bottom: pick(rnd, [5, 9]),
    delay: -fixed(between(rnd, 0, 1.8), 2),
  }));
}

export type Cloud = {
  width: number;
  top: number;
  duration: number;
  delay: number;
  fill: string;
  opacity: number;
};

export function makeClouds(
  count: number,
  seed: number,
  opts: {
    width: [number, number];
    top: [number, number];
    duration: [number, number];
    opacity: [number, number];
    fills: readonly string[];
  },
): Cloud[] {
  const rnd = seeded(seed);
  const span = opts.duration[1];
  return Array.from({ length: count }, (_, i) => ({
    width: Math.round(between(rnd, ...opts.width)),
    top: Math.round(between(rnd, ...opts.top)),
    duration: fixed(between(rnd, ...opts.duration)),
    // tekis taqsimlangan kechikish — bulutlar bir joyda to'planmasin
    delay: -fixed((span / count) * i + between(rnd, 0, 3)),
    fill: pick(rnd, opts.fills),
    opacity: fixed(between(rnd, ...opts.opacity), 2),
  }));
}

export type Ice = { left: number; top: number; duration: number; delay: number };

export function makeIce(count: number, seed: number): Ice[] {
  const rnd = seeded(seed);
  return Array.from({ length: count }, () => ({
    left: fixed(between(rnd, 3, 80)),
    top: fixed(between(rnd, 10, 85)),
    duration: fixed(between(rnd, 3, 4.2)),
    delay: -fixed(between(rnd, 0, 4.8)),
  }));
}

export type PageFlake = {
  left: number;
  kind: "dot" | "flake";
  size: number;
  color: string;
  duration: number;
  delay: number;
  alt: boolean;
};

/** Sahifa qori: och-ko'k kristallar va nuqtalar (oq fonda ko'rinadi), 14–26 s. */
export function makePageSnow(count: number, seed: number): PageFlake[] {
  const rnd = seeded(seed);
  return Array.from({ length: count }, (_, i) => {
    const flake = i % 3 === 0;
    return {
      left: fixed(between(rnd, 1, 99)),
      kind: flake ? "flake" : "dot",
      size: flake ? pick(rnd, [10, 12, 12, 14]) : pick(rnd, [4, 4, 4, 5, 6]),
      color: pick(rnd, ["#A5B4FC", "#7DD3FC", "#93C5FD"]),
      duration: fixed(between(rnd, 14, 26)),
      delay: -fixed(between(rnd, 0, 24)),
      alt: i % 2 === 1,
    };
  });
}

export function makePageRain(count: number, seed: number): Raindrop[] {
  const rnd = seeded(seed);
  return Array.from({ length: count }, () => ({
    left: fixed(between(rnd, 0, 112)),
    height: pick(rnd, [12, 14, 16, 18]),
    duration: fixed(between(rnd, 1.3, 1.9), 2),
    delay: -fixed(between(rnd, 0, 1.9), 2),
  }));
}

/** Gulchambar chiroqlari: ip shakli — `waves` ta yarim to'lqin (namunadagi Q-egri chiziqlar). */
export type Bulb = { left: number; top: number; color: string; delayClass: string };

const BULB_COLORS = ["#F87171", "#FBBF24", "#34D399", "#60A5FA", "#F472B6"] as const;

export function makeGarland(count: number, waves: number): Bulb[] {
  return Array.from({ length: count }, (_, i) => {
    const x = (i + 0.5) / count; // 0..1
    const t = (x * waves) % 1; // to'lqin ichidagi o'rni
    return {
      left: fixed(x * 100, 2),
      // y = 3 + 52·t·(1−t) — egri chiziq, chiroq undan 1px pastda osiladi
      top: fixed(4 + 52 * t * (1 - t)),
      color: BULB_COLORS[i % BULB_COLORS.length] as string,
      delayClass: i % 4 === 0 ? "" : `sd-d${i % 4}`,
    };
  });
}

export function garlandPath(waves: number): string {
  const w = 1000 / waves;
  let d = "M0 3";
  for (let i = 0; i < waves; i++) {
    d += ` Q${fixed(w * i + w / 2)} 29 ${fixed(w * (i + 1))} 3`;
  }
  return d;
}

/** Sumalaklar qatori (kenglikka moslab) — namunadagi o'lchamlarda. */
export type Icicle = { x1: number; tip: number; x2: number; len: number };

export function makeIcicles(width: number, seed: number): Icicle[] {
  const rnd = seeded(seed);
  const out: Icicle[] = [];
  let x = 4;
  while (x < width - 8) {
    const w = between(rnd, 5.6, 8.6);
    out.push({
      x1: fixed(x),
      tip: fixed(x + w / 2),
      x2: fixed(x + w),
      len: fixed(between(rnd, 7.5, 16)),
    });
    x += w + between(rnd, 4, 16);
  }
  return out;
}

export function iciclePath(items: readonly Icicle[]): string {
  return items.map((c) => `M${c.x1} 2 L${c.tip} ${c.len} L${c.x2} 2 Z`).join(" ");
}

/** Qor qalpog'i chizig'i (to'lqinli tepa, 2–3 ta osilgan tomchi) — 1000 birlik kenglikda. */
export function snowCapPath(seed: number): { d: string; drops: { cx: number; r: number }[] } {
  const rnd = seeded(seed);
  let d = "M0 9 L0 9";
  let x = 0;
  while (x < 1000) {
    const step = between(rnd, 22, 46);
    const nx = Math.min(1000, x + step);
    d += ` Q${fixed(x + step / 2)} ${fixed(between(rnd, -1, 2.5))} ${fixed(nx)} ${fixed(between(rnd, 1.5, 5.5))}`;
    x = nx;
  }
  d += " L1000 9 Z";
  const drops = [0.12, 0.27, 0.56, 0.95]
    .filter(() => rnd() > 0.25)
    .slice(0, 3)
    .map((p) => ({
      cx: fixed(p * 1000 + between(rnd, -30, 30)),
      r: fixed(between(rnd, 3.5, 6.5)),
    }));
  return { d, drops };
}
