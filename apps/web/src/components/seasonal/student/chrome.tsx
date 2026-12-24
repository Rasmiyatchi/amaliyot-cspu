/**
 * Talaba sarlavhasi va pastki menyusi (barcha `/student*` sahifalari):
 * C1 sumalaklar, C2 avatar qalpog'i, C9 menyu ustidagi qor uyumi / yurib o'tuvchi Qorbobo.
 */
import "../seasonal.css";

import { useLayoutEffect, useRef, useState } from "react";

import type { SeasonalMotion } from "@/lib/seasonal-decor";
import { cn } from "@/lib/utils";

import { WalkingQorbobo } from "../art/characters";
import { Hat } from "../art/props";
import { Icicles } from "../art/snow";
import { useSeasonalSync } from "../sync";

/** C1 — sarlavha pastki chetidagi sumalaklar (header `sticky` — ichki absolute unga bog'lanadi). */
export function HeaderIcicles({ motion }: { motion: SeasonalMotion }) {
  useSeasonalSync();
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const update = () => setWidth(Math.round(el.getBoundingClientRect().width));
    update();
    const ro = new ResizeObserver(update);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return (
    <div
      ref={ref}
      className={cn("sd-x", motion === "off" && "sd-still")}
      aria-hidden="true"
      style={{ left: 0, right: 0, top: "100%", height: 18 }}
    >
      <Icicles width={width} drips={motion !== "off"} />
    </div>
  );
}

/** C2 — avatar qalpog'i (rasmli avatarda ham). Avatar o'lchami o'zgarmaydi. */
export function AvatarHat() {
  useSeasonalSync();
  return (
    <div
      className="sd-x"
      aria-hidden="true"
      style={{ left: -8, top: -8, transform: "rotate(-22deg)", zIndex: 1 }}
    >
      <Hat />
    </div>
  );
}

/** C9 — «Bosh sahifa» belgisidagi kichik qalpoq. */
export function NavHomeHat() {
  useSeasonalSync();
  return (
    <div
      className="sd-x"
      aria-hidden="true"
      style={{ left: 7, top: -9, transform: "rotate(16deg)" }}
    >
      <Hat width={16} height={12} />
    </div>
  );
}

/** C9 — menyu tepa chetidagi qor uyumi (qishki) va qopli Qorbobo (Yangi yil). */
export function NavDecor({
  motion,
  drift,
  walker,
}: {
  motion: SeasonalMotion;
  drift: boolean;
  walker: boolean;
}) {
  useSeasonalSync();
  return (
    <>
      {drift && (
        <div className="sd-x" aria-hidden="true" style={{ left: 0, right: 0, top: -9 }}>
          <svg
            width="100%"
            height="12"
            viewBox="0 0 390 12"
            preserveAspectRatio="none"
            style={{ display: "block" }}
          >
            <path
              d="M0 12 L0 6 Q22 0.5 44 4.4 Q72 -1.0 100 5.5 Q128 -0.7 157 5.7 Q181 -0.8 205 5.1 Q231 0.8 256 6.2 Q274 -0.0 291 4.3 Q314 2.7 336 5.8 Q363 0.5 390 6.2 L390 12 Z"
              className="sd-cap-fill"
              strokeWidth="1"
              vectorEffect="non-scaling-stroke"
            />
          </svg>
        </div>
      )}
      {walker && motion !== "off" && (
        // 26 s sikl (15.6 s yurish), «Yengil» — 52 s; ekran chetidan tashqariga chiqmaydi
        <div
          className="sd-x"
          aria-hidden="true"
          style={{ left: 0, right: 0, bottom: "calc(100% - 4px)", height: 46, overflow: "hidden" }}
        >
          <div className={cn("sd-walk", motion === "light" && "sd-slow")}>
            <WalkingQorbobo />
          </div>
        </div>
      )}
    </>
  );
}
