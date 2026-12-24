/**
 * Talaba bosh sahifasidagi bezak (faqat `/student`): C3 progressdagi chana, C4 qor qalpoqlari,
 * C5 qorbola, C6 joriy bosqich o'yinchog'i, C7 lenta, C8 «Kelish» uchqunlari.
 * Hammasi absolute, `pointer-events: none`, `aria-hidden` — joylashuv o'zgarmaydi.
 */
import "../seasonal.css";

import { useEffect, useRef, useState, type CSSProperties } from "react";
import { useTranslation } from "react-i18next";

import { sledLeft, type SeasonalMotion } from "@/lib/seasonal-decor";
import { cn } from "@/lib/utils";

import { Snowman } from "../art/characters";
import { Bow } from "../art/props";
import { SnowCap } from "../art/snow";
import { SEASONAL_EVENT, type SeasonalEventDetail } from "../events";
import { useSeasonalSync } from "../sync";

/** C3 — to'lgan qism ustidagi konfet tayoqchasi chiziqlari (rang indigo qoladi). */
export function ProgressCane({ motion }: { motion: SeasonalMotion }) {
  useSeasonalSync();
  return <b className={cn("sd-cane", motion === "off" && "sd-still")} aria-hidden="true" />;
}

const PUFFS = [
  { left: 0, bottom: 3, size: 6, delay: 0 },
  { left: -6, bottom: 5, size: 5, delay: -0.5 },
  { left: -3, bottom: 2, size: 7, delay: -1 },
] as const;

/** C3 — chana: old tumshug'i to'lgan qism oxirida, ortidan qor changi ko'tariladi. */
export function ProgressSled({ percent, motion }: { percent: number; motion: SeasonalMotion }) {
  useSeasonalSync();
  return (
    <div
      className={cn("sd-x", motion === "off" && "sd-still")}
      aria-hidden="true"
      style={{ left: `max(0px, calc(${sledLeft(percent)}% - 41px))`, bottom: 2 }}
    >
      {motion !== "off" &&
        PUFFS.map((p) => (
          <i
            key={p.delay}
            className="sd-puf"
            style={{
              left: p.left,
              bottom: p.bottom,
              width: p.size,
              height: p.size,
              animationDelay: `${p.delay}s`,
            }}
          />
        ))}
      <svg
        className="sd-sled"
        width="46"
        height="30"
        viewBox="-3 -11 44 30"
        style={{ display: "block", overflow: "visible" }}
      >
        <path
          d="M2 17 L30 17 Q37 17 37 11"
          stroke="#B45309"
          strokeWidth="2"
          fill="none"
          strokeLinecap="round"
        />
        <path
          d="M2 17 Q-1.5 17 0 13.5"
          stroke="#B45309"
          strokeWidth="2"
          fill="none"
          strokeLinecap="round"
        />
        <path d="M9 13 V17 M25 13 V17" stroke="#B45309" strokeWidth="1.4" />
        <circle cx="25" cy="3.5" r="4.6" fill="#92400E" />
        <rect x="23.5" y="-1.6" width="3" height="2" rx=".8" fill="#FBBF24" />
        <rect x="10" y="-1" width="9" height="9" rx="3" fill="#DC2626" />
        <circle cx="14.5" cy="-3.2" r="3.3" fill="#FCD9BD" />
        <path
          d="M11.4 -3.2 Q11.4 3 14.5 4 Q17.6 3 17.6 -3.2 Q16 -1.4 14.5 -1.6 Q13 -1.4 11.4 -3.2 Z"
          fill="#F8FAFC"
        />
        <circle cx="13.4" cy="-4" r=".6" fill="#1E293B" />
        <circle cx="15.6" cy="-4" r=".6" fill="#1E293B" />
        <path d="M11.2 -5 Q12.5 -11 17.6 -7.6 Q18.6 -6.6 18.2 -5 Z" fill="#DC2626" />
        <rect x="10.8" y="-6" width="7.6" height="2" rx="1" fill="#F8FAFC" />
        <circle cx="18.4" cy="-8.4" r="1.3" fill="#F8FAFC" />
        <path d="M4 6 L28 6 Q33 6 33 12 L6 13 Z" fill="#DC2626" />
        <path d="M6 9 H31" stroke="#FBBF24" strokeWidth="1" />
      </svg>
    </div>
  );
}

/** C4 — kartaning tepa chetidagi qor qalpog'i (kartaga `relative` beriladi). */
export function CardSnowCap({ seed }: { seed: number }) {
  useSeasonalSync();
  return <SnowCap seed={seed} />;
}

/** C5 — «Joriy bosqich» kartasidagi qorbola (progress chizig'iga tegmaydi). */
export function CardSnowman({ motion }: { motion: SeasonalMotion }) {
  useSeasonalSync();
  return (
    <div
      className={cn("sd-x", motion === "off" && "sd-still")}
      aria-hidden="true"
      style={{ right: 18, top: -22, zIndex: 3 }}
    >
      <Snowman />
    </div>
  );
}

/** C7 — «Bugungi davomat» kartasining o'ng tepa burchagidagi lenta. */
export function CardBow() {
  useSeasonalSync();
  return (
    <div className="sd-x" aria-hidden="true" style={{ right: 20, top: -13, zIndex: 3 }}>
      <Bow />
    </div>
  );
}

/** C6 — joriy bosqich doirasi archa o'yinchog'i kabi: oltin halqa, ilmoq va ip, yaltirash. */
export function StepOrnament({ motion }: { motion: SeasonalMotion }) {
  useSeasonalSync();
  return (
    <span
      className={cn("sd-x", motion === "off" && "sd-still")}
      aria-hidden="true"
      style={{ inset: 0 }}
    >
      <i className="sd-orn" />
      <svg
        width="10"
        height="11"
        viewBox="0 0 10 11"
        style={{ position: "absolute", left: 9, top: -10 }}
      >
        <path d="M5 0 V6" stroke="#FBBF24" strokeWidth="1" />
        <rect x="2.5" y="5.5" width="5" height="4.5" rx="1" fill="#FBBF24" />
      </svg>
      <i
        style={{
          position: "absolute",
          left: 6,
          top: 5,
          width: 7,
          height: 4,
          borderRadius: "50%",
          background: "rgba(255,255,255,.5)",
          transform: "rotate(-30deg)",
        }}
      />
    </span>
  );
}

/** C8 — 16 ta yulduz va qor uchquni (namunadagi yo'nalishlar). */
const BURST: { dx: number; dy: number; rot: number; delay: number }[] = [
  { dx: 150, dy: 4, rot: -200, delay: 0.1 },
  { dx: 132, dy: 38, rot: -200, delay: 0.03 },
  { dx: 62, dy: 43, rot: -200, delay: 0.06 },
  { dx: 45, dy: 48, rot: -200, delay: 0.03 },
  { dx: 4, dy: 55, rot: 200, delay: 0.1 },
  { dx: -39, dy: 74, rot: 200, delay: 0.02 },
  { dx: -58, dy: 39, rot: -200, delay: 0.1 },
  { dx: -159, dy: 23, rot: -200, delay: 0.02 },
  { dx: -165, dy: 7, rot: -200, delay: 0.06 },
  { dx: -160, dy: -22, rot: 200, delay: 0.02 },
  { dx: -94, dy: -40, rot: -200, delay: 0.02 },
  { dx: -57, dy: -54, rot: -200, delay: 0.1 },
  { dx: 6, dy: -74, rot: 200, delay: 0.01 },
  { dx: 65, dy: -57, rot: 200, delay: 0.04 },
  { dx: 77, dy: -39, rot: -200, delay: 0.03 },
  { dx: 120, dy: -13, rot: 200, delay: 0.05 },
];
const BURST_SIZES = [16, 12, 12] as const;

type Area = { left: number; top: number; width: number; height: number };

/**
 * C8 — check-in muvaffaqiyatli bo'lgach (`chdpu:seasonal` hodisasi) 1.5 s uchqunlar va
 * «Barakalla!» yozuvi. Karta ichida oxirgi bola sifatida turadi va «Kelish» tugmasi joyini
 * (`[data-sd-checkin-area]` ning birinchi bolasi) o'lchaydi. Toast saqlanadi.
 */
export function CheckInBurst() {
  const { t } = useTranslation();
  const ref = useRef<HTMLDivElement>(null);
  const [burst, setBurst] = useState<{ id: number; area: Area } | null>(null);

  useEffect(() => {
    let timer = 0;
    const onEvent = (e: Event) => {
      const detail = (e as CustomEvent<SeasonalEventDetail>).detail;
      if (detail?.type !== "checkin") return;
      const host = ref.current?.parentElement;
      const target = host?.querySelector("[data-sd-checkin-area] > :first-child");
      if (!host || !target) return;
      const h = host.getBoundingClientRect();
      const r = target.getBoundingClientRect();
      setBurst({
        id: Date.now(),
        area: {
          left: r.left - h.left,
          top: r.top - h.top,
          width: r.width,
          height: Math.min(r.height, 80),
        },
      });
      window.clearTimeout(timer);
      timer = window.setTimeout(() => setBurst(null), 1700);
    };
    window.addEventListener(SEASONAL_EVENT, onEvent);
    return () => {
      window.removeEventListener(SEASONAL_EVENT, onEvent);
      window.clearTimeout(timer);
    };
  }, []);

  return (
    // `display: contents` — o'rovchi o'zi quti hosil qilmaydi (joylashuvga ta'sir yo'q)
    <div ref={ref} aria-hidden="true" style={{ display: "contents", pointerEvents: "none" }}>
      {burst && (
        <div key={burst.id} className="sd-burst" style={burst.area}>
          {BURST.map((b, i) => {
            const star = i % 2 === 0;
            const size = BURST_SIZES[i % 3];
            const color = star
              ? i % 4 === 0
                ? "#FBBF24"
                : "#F472B6"
              : i % 4 === 1
                ? "#60A5FA"
                : "#34D399";
            const style = {
              "--sd-dx": `${b.dx}px`,
              "--sd-dy": `${b.dy}px`,
              "--sd-rot": `${b.rot}deg`,
              animationDelay: `${b.delay}s`,
            } as CSSProperties;
            return star ? (
              <svg
                key={i}
                className="sd-bp"
                width={size}
                height={size}
                viewBox="-10 -10 20 20"
                style={style}
              >
                <path d="M0-10 2.4-2.4 10 0 2.4 2.4 0 10-2.4 2.4-10 0-2.4-2.4Z" fill={color} />
              </svg>
            ) : (
              <svg
                key={i}
                className="sd-bp"
                width={size}
                height={size}
                viewBox="-7 -7 14 14"
                style={style}
              >
                <path
                  d="M0-6V6M-5.2-3 5.2 3M-5.2 3 5.2-3"
                  stroke={color}
                  strokeWidth="1.6"
                  strokeLinecap="round"
                />
              </svg>
            );
          })}
          <div className="sd-brv">{t("seasonal.checkinBravo")}</div>
        </div>
      )}
    </div>
  );
}
