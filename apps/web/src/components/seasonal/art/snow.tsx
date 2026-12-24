/**
 * Qor va muz: qor uyumi, tepalik, sumalaklar, qor qalpog'i.
 * Gradient `id` lari `useId()` bilan noyob — bir sahifada bir necha marta chizilsa to'qnashmaydi.
 */
import { useMemo, type CSSProperties } from "react";

import { iciclePath, makeIcicles, snowCapPath } from "../particles";
import { useSvgId } from "./use-svg-id";

function DriftGradient({ id }: { id: string }) {
  return (
    <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stopColor="#F8FAFC" stopOpacity=".95" />
      <stop offset="1" stopColor="#C7D2FE" stopOpacity=".75" />
    </linearGradient>
  );
}

/** Banner bo'ylab pastdagi qor uyumi. */
export function Drift({ height }: { height: number }) {
  const id = useSvgId("sd-dft");
  return (
    <svg
      width="100%"
      height={height}
      viewBox="0 0 1000 30"
      preserveAspectRatio="none"
      style={{ position: "absolute", left: 0, bottom: 0 }}
    >
      <defs>
        <DriftGradient id={id} />
      </defs>
      <path
        d="M0 30 L0 18 Q60 9 130 15 T280 13 T430 17 T580 10 T760 15 T900 11 T1000 16 L1000 30 Z"
        fill={`url(#${id})`}
      />
    </svg>
  );
}

/** Desk sahnasi ostidagi qor tepaligi. 300×34 */
export function Hill() {
  const id = useSvgId("sd-hill");
  return (
    <svg
      width="300"
      height="34"
      viewBox="0 0 300 34"
      style={{ position: "absolute", left: -14, bottom: 0 }}
    >
      <defs>
        <DriftGradient id={id} />
      </defs>
      <ellipse cx="150" cy="40" rx="150" ry="26" fill={`url(#${id})`} />
    </svg>
  );
}

/** Sarlavha pastki chetidagi sumalaklar qatori (kenglikka moslab), ba'zilaridan tomchi tomadi. */
export function Icicles({ width, drips }: { width: number; drips: boolean }) {
  const id = useSvgId("sd-icg");
  const items = useMemo(() => makeIcicles(Math.max(0, width), 1224), [width]);
  const dripAt = useMemo(
    () =>
      items
        .filter((_, i) => i % 6 === 1)
        .map((c, i) => ({ left: c.tip - 1.5, top: c.len - 1.5, delay: -((i * 1.3) % 5) - 0.2 })),
    [items],
  );
  if (width <= 0) return null;
  return (
    <>
      <svg
        width={width}
        height="18"
        viewBox={`0 0 ${width} 18`}
        style={{ display: "block", overflow: "visible" }}
      >
        <defs>
          <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#FFFFFF" />
            <stop offset="1" stopColor="#BFDBFE" />
          </linearGradient>
        </defs>
        <rect
          x="0"
          y="0"
          width={width}
          height="3"
          rx="1.5"
          fill="#F8FAFC"
          stroke="#DBEAFE"
          strokeWidth=".8"
        />
        <path
          d={iciclePath(items)}
          fill={`url(#${id})`}
          stroke="#93C5FD"
          strokeWidth=".6"
          strokeLinejoin="round"
        />
      </svg>
      {drips &&
        dripAt.map((d) => (
          <i
            key={d.left}
            className="sd-drp"
            style={{ left: d.left, top: d.top, animationDelay: `${d.delay.toFixed(1)}s` }}
          />
        ))}
    </>
  );
}

/** Kartaning tepa chetidagi qor qalpog'i: to'lqinli oq qor, och-ko'k chet, 2–3 tomchi. */
export function SnowCap({ seed, style }: { seed: number; style?: CSSProperties }) {
  const cap = useMemo(() => snowCapPath(seed), [seed]);
  return (
    <div
      className="sd-x"
      aria-hidden="true"
      style={{ left: -2, right: -2, top: -9, height: 18, zIndex: 2, ...style }}
    >
      <svg
        width="100%"
        height="12"
        viewBox="0 0 1000 12"
        preserveAspectRatio="none"
        style={{ display: "block", overflow: "visible" }}
      >
        <path
          d={cap.d}
          className="sd-cap-fill"
          strokeWidth="1"
          strokeLinejoin="round"
          vectorEffect="non-scaling-stroke"
        />
        <path
          d="M6 7.5 H994"
          className="sd-cap-line"
          strokeWidth="2"
          strokeLinecap="round"
          opacity=".8"
          vectorEffect="non-scaling-stroke"
        />
      </svg>
      {cap.drops.map((d) => (
        <svg
          key={d.cx}
          width={d.r * 2 + 2}
          height={d.r + 3}
          viewBox={`${-d.r - 1} -1 ${d.r * 2 + 2} ${d.r + 3}`}
          style={{
            position: "absolute",
            left: `calc(${d.cx / 10}% - ${d.r + 1}px)`,
            top: 8,
            overflow: "visible",
          }}
        >
          {/* to'ldirish qalpoq chetini yopadi, chiziq faqat tomchi egri chizig'ida */}
          <path
            d={`M${-d.r} -1.2 L${-d.r} 0 Q${-d.r * 0.8} ${d.r} 0 ${d.r} Q${d.r * 0.8} ${d.r} ${d.r} 0 L${d.r} -1.2 Z`}
            className="sd-cap-fill"
            style={{ stroke: "none" }}
          />
          <path
            d={`M${-d.r} 0 Q${-d.r * 0.8} ${d.r} 0 ${d.r} Q${d.r * 0.8} ${d.r} ${d.r} 0`}
            className="sd-cap-fill"
            style={{ fill: "none" }}
            strokeWidth="1"
            strokeLinecap="round"
          />
        </svg>
      ))}
    </div>
  );
}
