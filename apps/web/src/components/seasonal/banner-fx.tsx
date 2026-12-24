/**
 * Banner ichidagi bezak qatlami (`.dash-welcome` ning birinchi bolasi, `.sd-fx`).
 * Joy egallamaydi, bosishni to'smaydi, `aria-hidden`. Lazy chunk: bezak o'chiq bo'lsa yuklanmaydi.
 */
import "./seasonal.css";

import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type RefObject,
} from "react";

import {
  bannerVariant,
  countdownText,
  particleCount,
  type SeasonalMotion,
  type SeasonalTheme,
} from "@/lib/seasonal-decor";
import { cn } from "@/lib/utils";

import { PeekQorbobo, Qorbobo, Qorqiz } from "./art/characters";
import { Archa, Bauble, Firework, Gifts, Sleigh } from "./art/props";
import { Drift, Hill } from "./art/snow";
import {
  garlandPath,
  makeClouds,
  makeGarland,
  makeIce,
  makeRain,
  makeRipples,
  makeSnow,
  makeSparkles,
  makeStars,
  type Cloud,
} from "./particles";
import { useCountdownLabels, useNow } from "./use-now";
import { useSeasonalSync } from "./sync";

type Variant = "desk" | "phone";
type LayerProps = { variant: Variant; motion: SeasonalMotion };

export type BannerFxProps = {
  decor: { theme: SeasonalTheme; motion: SeasonalMotion };
};

/** Mavzu almashganda qatlamlar 1.4 s opacity bilan o'tadi; o'chayotgani keyin olib tashlanadi. */
function useCrossfade(theme: SeasonalTheme) {
  const [layers, setLayers] = useState<{ theme: SeasonalTheme; shown: boolean }[]>([
    { theme, shown: false },
  ]);
  const [prevTheme, setPrevTheme] = useState(theme);
  if (prevTheme !== theme) {
    setPrevTheme(theme);
    setLayers((ls) => [
      ...ls.filter((l) => l.theme !== theme).map((l) => ({ ...l, shown: false })),
      { theme, shown: false },
    ]);
  }
  useEffect(() => {
    let inner = 0;
    const outer = requestAnimationFrame(() => {
      inner = requestAnimationFrame(() =>
        setLayers((ls) => ls.map((l) => (l.theme === theme ? { ...l, shown: true } : l))),
      );
    });
    const timer = window.setTimeout(
      () => setLayers((ls) => ls.filter((l) => l.theme === theme)),
      1500,
    );
    return () => {
      cancelAnimationFrame(outer);
      cancelAnimationFrame(inner);
      window.clearTimeout(timer);
    };
  }, [theme]);
  return layers;
}

const SHADE: Record<Variant, string> = {
  desk: "radial-gradient(50% 90% at 18% 55%, rgba(30,27,75,.62), rgba(30,27,75,0) 78%), radial-gradient(20% 75% at 93% 50%, rgba(30,27,75,.55), rgba(30,27,75,0) 80%)",
  phone:
    "radial-gradient(80% 95% at 26% 55%, rgba(30,27,75,.62), rgba(30,27,75,0) 78%), radial-gradient(32% 60% at 90% 48%, rgba(30,27,75,.5), rgba(30,27,75,0) 80%)",
};

const SNOW_OPACITY: Partial<Record<SeasonalTheme, number>> = {
  night: 1,
  newyear: 0.85,
  frost: 0.55,
};

/**
 * Banner matnining (birinchi bola — sarlavha ustuni) o'ng cheti, banner chap chetidan px da.
 * Kompyuter sahnasi shu chiziqqa yetsa yashiriladi: uzun ism/tashkilot nomi doim o'qiladi.
 */
function useTextRight(rootRef: RefObject<HTMLDivElement | null>, enabled: boolean): number {
  const [right, setRight] = useState(0);
  useLayoutEffect(() => {
    const fx = rootRef.current;
    const host = fx?.parentElement;
    if (!enabled || !fx || !host) return;
    let frame = 0;
    const measure = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const text = [...host.children].find((c) => c !== fx);
        if (!text) return setRight(0);
        const left = host.getBoundingClientRect().left;
        const range = document.createRange();
        const walker = document.createTreeWalker(text, NodeFilter.SHOW_TEXT);
        let max = 0;
        for (let n = walker.nextNode(); n; n = walker.nextNode()) {
          if (!n.textContent?.trim()) continue;
          range.selectNodeContents(n);
          for (const r of range.getClientRects()) max = Math.max(max, r.right - left);
        }
        setRight(Math.round(max));
      });
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(host);
    const mo = new MutationObserver(measure);
    for (const c of host.children) {
      if (c !== fx) mo.observe(c, { subtree: true, childList: true, characterData: true });
    }
    void document.fonts?.ready.then(measure);
    return () => {
      cancelAnimationFrame(frame);
      ro.disconnect();
      mo.disconnect();
    };
  }, [rootRef, enabled]);
  return enabled ? right : 0;
}

export default function BannerFx({ decor }: BannerFxProps) {
  useSeasonalSync();
  const rootRef = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const el = rootRef.current;
    if (!el) return;
    const measure = () => setWidth(el.getBoundingClientRect().width);
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const variant = bannerVariant(width);
  const layers = useCrossfade(decor.theme);
  const anyShown = layers.some((l) => l.shown);
  const { motion } = decor;
  const textRight = useTextRight(rootRef, variant === "desk" && decor.theme === "newyear");

  return (
    <div ref={rootRef} className={cn("sd-fx", motion === "off" && "sd-still")} aria-hidden="true">
      {width > 0 && (
        <>
          {layers.map((l) => (
            <div key={l.theme} className="sd-layer" style={{ opacity: l.shown ? 1 : 0 }}>
              <ThemeBack theme={l.theme} variant={variant} motion={motion} />
            </div>
          ))}
          <div
            className="sd-layer"
            style={{ opacity: anyShown ? 1 : 0, background: SHADE[variant] }}
          />
          {layers
            .filter((l) => l.theme === "newyear")
            .map((l) => (
              <div
                key={`front-${l.theme}`}
                className="sd-layer"
                style={{ opacity: l.shown ? 1 : 0 }}
              >
                <NewYearFront variant={variant} width={width} textRight={textRight} />
              </div>
            ))}
        </>
      )}
    </div>
  );
}

function ThemeBack({ theme, variant, motion }: { theme: SeasonalTheme } & LayerProps) {
  const snow = SNOW_OPACITY[theme];
  return (
    <>
      {theme === "night" && <NightBack variant={variant} motion={motion} />}
      {theme === "newyear" && <NewYearBack variant={variant} motion={motion} />}
      {theme === "rain" && <RainBack variant={variant} motion={motion} />}
      {theme === "cloudy" && <CloudyBack variant={variant} motion={motion} />}
      {theme === "frost" && <FrostBack variant={variant} motion={motion} />}
      {snow !== undefined && (
        <div className="sd-pt" style={{ opacity: snow }}>
          <Snow variant={variant} motion={motion} />
        </div>
      )}
    </>
  );
}

function Snow({ variant, motion }: LayerProps) {
  const flakes = useMemo(
    () =>
      makeSnow(particleCount(variant === "desk" ? 46 : 20, motion), variant === "desk" ? 46 : 20),
    [variant, motion],
  );
  return (
    <>
      {flakes.map((f, i) => (
        <i
          key={i}
          className={cn("sd-sn", f.alt && "sd-b")}
          style={{
            left: `${f.left}%`,
            width: f.size,
            height: f.size,
            background: `rgba(255,255,255,${f.alpha})`,
            animationDuration: `${f.duration}s`,
            animationDelay: `${f.delay}s`,
          }}
        />
      ))}
    </>
  );
}

// ─── Qorli kecha ──────────────────────────────────────────────────────────────

function NightBack({ variant }: LayerProps) {
  const desk = variant === "desk";
  const stars = useMemo(() => makeStars(desk ? 18 : 9, desk ? 18 : 9), [desk]);
  return (
    <>
      <div
        className="sd-au"
        style={{
          left: "8%",
          top: -70,
          width: "62%",
          height: 150,
          background: "radial-gradient(closest-side, rgba(45,212,191,.55), rgba(45,212,191,0))",
        }}
      />
      <div
        className="sd-au"
        style={{
          left: "38%",
          top: -60,
          width: "55%",
          height: 130,
          animationDuration: "21s",
          animationDelay: "-7s",
          background: "radial-gradient(closest-side, rgba(167,139,250,.5), rgba(167,139,250,0))",
        }}
      />
      {stars.map((s, i) => (
        <i
          key={i}
          className="sd-st"
          style={{
            left: `${s.left}%`,
            top: `${s.top}%`,
            width: s.size,
            height: s.size,
            animationDuration: `${s.duration}s`,
            animationDelay: `${s.delay}s`,
          }}
        />
      ))}
      <i
        className="sd-ss"
        style={
          desk ? { left: "14%", top: "14%", width: 110 } : { left: "8%", top: "14%", width: 60 }
        }
      />
      <i
        className="sd-moon-glow"
        style={
          desk
            ? { left: "63%", top: 22, width: 34, height: 34 }
            : { right: 14, top: 9, width: 22, height: 22 }
        }
      />
      <svg
        className="sd-moon"
        width={desk ? 34 : 22}
        height={desk ? 34 : 22}
        viewBox="0 0 42 42"
        style={desk ? { left: "63%", top: 22 } : { right: 14, top: 9 }}
      >
        <path d="M30 6a16 16 0 1 0 6 26A13 13 0 0 1 30 6Z" fill="#FDE68A" />
      </svg>
    </>
  );
}

// ─── Yangi yil ────────────────────────────────────────────────────────────────

const FIREWORKS = [
  {
    size: 76,
    ray: 35,
    dot: 36,
    color: "#FDE68A",
    duration: 7,
    delay: 0,
    style: { right: 440, top: 4 },
  },
  {
    size: 66,
    ray: 30,
    dot: 32,
    color: "#F9A8D4",
    duration: 8.5,
    delay: -3.4,
    style: { right: 198, top: -6 },
  },
  {
    size: 54,
    ray: 25,
    dot: 26,
    color: "#A5F3FC",
    duration: 9.5,
    delay: -5.6,
    style: { right: 330, top: 26 },
  },
] as const;

function NewYearBack({ variant, motion }: LayerProps) {
  const desk = variant === "desk";
  const waves = desk ? 6 : 3;
  const bulbs = useMemo(() => makeGarland(desk ? 31 : 13, waves), [desk, waves]);
  const sparks = useMemo(() => makeSparkles(desk ? 12 : 6, desk ? 12 : 6), [desk]);
  return (
    <>
      <div
        className="sd-layer"
        style={{
          background:
            "radial-gradient(60% 90% at 0% 100%, rgba(239,68,68,.32), rgba(239,68,68,0) 70%), radial-gradient(45% 80% at 100% 100%, rgba(251,191,36,.22), rgba(251,191,36,0) 70%)",
        }}
      />
      <svg
        width="100%"
        height="30"
        viewBox="0 0 1000 30"
        preserveAspectRatio="none"
        style={{ position: "absolute", left: 0, top: 0 }}
      >
        <path
          d={garlandPath(waves)}
          fill="none"
          stroke="#065F46"
          strokeWidth="1.6"
          vectorEffect="non-scaling-stroke"
        />
      </svg>
      {bulbs.map((b, i) => (
        <i
          key={i}
          className={cn("sd-bl", b.delayClass)}
          style={{
            left: `${b.left}%`,
            top: b.top,
            background: b.color,
            boxShadow: `0 0 8px 2px ${b.color}99`,
          }}
        />
      ))}
      {sparks.map((s, i) => (
        <svg
          key={i}
          className="sd-sp"
          width={s.size}
          height={s.size}
          viewBox="-10 -10 20 20"
          style={{
            left: `${s.left}%`,
            top: `${s.top}%`,
            animationDuration: `${s.duration}s`,
            animationDelay: `${s.delay}s`,
          }}
        >
          <path d="M0-10 2-2 10 0 2 2 0 10-2 2-10 0-2-2Z" fill={s.color} />
        </svg>
      ))}
      {motion !== "off" && (
        <div className="sd-hm">
          <div className={cn("sd-fly", !desk && "sd-p")}>
            {desk ? <Sleigh width={182} height={38} /> : <Sleigh width={100} height={21} />}
          </div>
        </div>
      )}
      {desk &&
        motion !== "off" &&
        FIREWORKS.map((f) => (
          <Firework
            key={f.color}
            size={f.size}
            ray={f.ray}
            dot={f.dot}
            color={f.color}
            duration={f.duration}
            delay={f.delay}
            style={f.style}
          />
        ))}
    </>
  );
}

/** Sahna va taxtacha — matn soyasidan yuqorida, banner matnidan pastda (matnni to'smaydi). */
function NewYearFront({
  variant,
  width,
  textRight,
}: {
  variant: Variant;
  width: number;
  textRight: number;
}) {
  const now = useNow();
  const labels = useCountdownLabels();
  if (variant === "phone") {
    return (
      <>
        <div
          className="sd-pk"
          style={{ right: 8, bottom: 0, display: "flex", alignItems: "flex-end", gap: 1 }}
        >
          {/* taxtacha banner pastki padding'ida — uzun matn ham uning ostida qolmaydi */}
          <div className="sd-sgp" style={{ fontSize: 10, padding: "3px 7px", marginBottom: 3 }}>
            <b>{countdownText(now, true, labels)}</b>
          </div>
          <PeekQorbobo />
        </div>
        <Drift height={12} />
        <Bauble string={18} color="#EF4444" duration={2.6} delay={0} style={{ right: 78 }} />
        <Bauble string={28} color="#FBBF24" duration={3.1} delay={-1.2} style={{ right: 54 }} />
        <Bauble string={14} color="#60A5FA" duration={2.8} delay={-0.6} style={{ right: 30 }} />
      </>
    );
  }
  // Tor kompyuter bannerida (talaba ~768px) sahna biroz kichrayadi — raqamga tegmaydi
  const scale = Math.min(1, Math.max(0.8, (width - 300) / 600));
  const box = (extra: CSSProperties): CSSProperties => ({
    position: "absolute",
    right: 190,
    transform: `scale(${scale.toFixed(3)})`,
    ...extra,
  });
  // Sahna matnga 12px dan yaqin kelsa — yashiriladi (gulchambar, taxtacha, qor qoladi)
  const clash = textRight > 0 && textRight + 12 > width - 190 - 280 * scale;
  return (
    <>
      <Drift height={22} />
      <div
        style={box({
          bottom: 0,
          width: 280,
          height: 112,
          transformOrigin: "100% 100%",
          opacity: clash ? 0 : 1,
          transition: "opacity .4s ease",
        })}
      >
        <Hill />
        <Qorbobo className="sd-bob" style={{ left: 0, bottom: 6 }} />
        <Archa style={{ left: 96, bottom: 8 }} />
        <Gifts style={{ left: 132, bottom: 2 }} />
        <Qorqiz className="sd-bob" style={{ left: 204, bottom: 6, animationDelay: "-1.4s" }} />
      </div>
      <div style={box({ top: 0, width: 300, height: 64, transformOrigin: "100% 0" })}>
        <Bauble string={22} color="#EF4444" duration={2.6} delay={0} style={{ left: 6 }} />
        <Bauble string={36} color="#60A5FA" duration={3.2} delay={-1.1} style={{ left: 34 }} />
        <Bauble string={16} color="#F472B6" duration={2.9} delay={-0.5} style={{ left: 270 }} />
        <div className="sd-sg" style={{ left: 92 }}>
          <i style={{ left: "22%" }} />
          <i style={{ right: "22%" }} />
          <div className="sd-sgp">
            <b>{countdownText(now, false, labels)}</b>
          </div>
        </div>
      </div>
    </>
  );
}

// ─── Yomg'ir ──────────────────────────────────────────────────────────────────

function CloudShape({ cloud }: { cloud: Cloud }) {
  return (
    <div
      className="sd-cw"
      style={{ animationDuration: `${cloud.duration}s`, animationDelay: `${cloud.delay}s` }}
    >
      <svg
        width={cloud.width}
        height={Math.round((cloud.width * 84) / 200)}
        viewBox="0 0 200 84"
        style={{ top: cloud.top }}
      >
        <g fill={cloud.fill} opacity={cloud.opacity}>
          <circle cx="58" cy="50" r="26" />
          <circle cx="92" cy="36" r="32" />
          <circle cx="130" cy="44" r="25" />
          <circle cx="160" cy="56" r="18" />
          <rect x="34" y="50" width="142" height="30" rx="15" />
        </g>
      </svg>
    </div>
  );
}

function RainBack({ variant, motion }: LayerProps) {
  const desk = variant === "desk";
  const clouds = useMemo(
    () =>
      desk
        ? makeClouds(6, 601, {
            width: [350, 464],
            top: [-28, -8],
            duration: [38, 60],
            opacity: [0.82, 0.91],
            fills: ["#334155", "#334155", "#475569", "#1E293B"],
          })
        : makeClouds(4, 401, {
            width: [170, 177],
            top: [-32, -24],
            duration: [38, 60],
            opacity: [0.72, 0.87],
            fills: ["#334155", "#334155", "#475569"],
          }),
    [desk],
  );
  const drops = useMemo(
    () => makeRain(particleCount(desk ? 60 : 26, motion), desk ? 60 : 26),
    [desk, motion],
  );
  const ripples = useMemo(
    () => makeRipples(particleCount(desk ? 9 : 4, motion), desk ? 9 : 4),
    [desk, motion],
  );
  return (
    <>
      <div
        className="sd-layer"
        style={{
          background:
            "linear-gradient(180deg, rgba(15,23,42,.55) 0%, rgba(15,23,42,.18) 45%, rgba(15,23,42,0) 75%)",
        }}
      />
      <div
        className="sd-flash"
        style={
          desk
            ? { left: "52%", top: -50, width: 300, height: 120 }
            : { left: "40%", top: -50, width: 160, height: 120 }
        }
      />
      <div className="sd-hm">
        {clouds.map((c, i) => (
          <CloudShape key={i} cloud={c} />
        ))}
      </div>
      <div className="sd-pt">
        {drops.map((d, i) => (
          <i
            key={i}
            className="sd-rd"
            style={{
              left: `${d.left}%`,
              height: d.height,
              animationDuration: `${d.duration}s`,
              animationDelay: `${d.delay}s`,
            }}
          />
        ))}
      </div>
      {ripples.map((r, i) => (
        <i
          key={i}
          className="sd-rp"
          style={{ left: `${r.left}%`, bottom: r.bottom, animationDelay: `${r.delay}s` }}
        />
      ))}
    </>
  );
}

// ─── Bulutli ──────────────────────────────────────────────────────────────────

function CloudyBack({ variant }: LayerProps) {
  const desk = variant === "desk";
  const clouds = useMemo(
    () =>
      desk
        ? makeClouds(8, 801, {
            width: [254, 389],
            top: [-2, 66],
            duration: [46, 80],
            opacity: [0.12, 0.23],
            fills: ["#FFFFFF"],
          })
        : makeClouds(5, 501, {
            width: [112, 137],
            top: [5, 45],
            duration: [46, 80],
            opacity: [0.15, 0.26],
            fills: ["#FFFFFF"],
          }),
    [desk],
  );
  return (
    <>
      {desk ? (
        <>
          <div
            className="sd-ray"
            style={{ left: "calc(57% - 190px)", top: -190, width: 380, height: 380 }}
          />
          <div
            className="sd-sun"
            style={{ left: "calc(57% - 140px)", top: -140, width: 280, height: 280 }}
          />
        </>
      ) : (
        <>
          <div className="sd-ray" style={{ right: -70, top: -110, width: 240, height: 240 }} />
          <div className="sd-sun" style={{ right: -40, top: -80, width: 180, height: 180 }} />
        </>
      )}
      <div className="sd-hm">
        {clouds.map((c, i) => (
          <CloudShape key={i} cloud={c} />
        ))}
      </div>
    </>
  );
}

// ─── Muzli tong ───────────────────────────────────────────────────────────────

function Crystal({ size, style }: { size: number; style: CSSProperties }) {
  return (
    <svg className="sd-cr" width={size} height={size} viewBox="-60 -60 120 120" style={style}>
      <g stroke="#E0F2FE" strokeWidth="2.2" strokeLinecap="round" fill="none">
        <path d="M0-52V52M-45-26 45 26M-45 26 45-26" />
        <path d="M-9-40 0-30 9-40M-9 40 0 30 9 40M-39-12-26-15-30-28M39 12 26 15 30 28M-39 12-26 15-30 28M39-12 26-15 30-28" />
      </g>
    </svg>
  );
}

function FrostBack({ variant }: LayerProps) {
  const desk = variant === "desk";
  const ice = useMemo(() => makeIce(desk ? 14 : 7, desk ? 14 : 7), [desk]);
  return (
    <>
      <div
        className="sd-layer"
        style={{
          background:
            "linear-gradient(0deg, rgba(244,114,182,.4) 0%, rgba(56,189,248,.2) 38%, rgba(56,189,248,0) 72%)",
        }}
      />
      <div
        className="sd-layer"
        style={{
          background:
            "radial-gradient(35% 60% at 0% 0%, rgba(224,242,254,.22), rgba(224,242,254,0) 70%), radial-gradient(35% 60% at 100% 100%, rgba(224,242,254,.18), rgba(224,242,254,0) 70%)",
        }}
      />
      {desk ? (
        <>
          <Crystal size={150} style={{ right: -50, top: -50, opacity: 0.32 }} />
          <Crystal
            size={120}
            style={{ left: "38%", bottom: -60, opacity: 0.24, animationDirection: "reverse" }}
          />
        </>
      ) : (
        <>
          <Crystal size={110} style={{ right: -36, top: -36, opacity: 0.32 }} />
          <Crystal
            size={88}
            style={{ left: -30, bottom: -44, opacity: 0.24, animationDirection: "reverse" }}
          />
        </>
      )}
      {ice.map((c, i) => (
        <i
          key={i}
          className="sd-ic"
          style={{
            left: `${c.left}%`,
            top: `${c.top}%`,
            animationDuration: `${c.duration}s`,
            animationDelay: `${c.delay}s`,
          }}
        />
      ))}
    </>
  );
}
