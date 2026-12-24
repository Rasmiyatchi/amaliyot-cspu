/**
 * Sahifa ustidagi shaffof qatlam (`scope = "page"`): faqat uchta bosh sahifada, asosiy kontent
 * maydoni ustida (sidebar ustida emas). `position: fixed; z-index: 30` — sarlavha va menyu
 * (z-40), Dialog/Sheet (z-50) ostida. Bosishni to'smaydi.
 */
import "./seasonal.css";

import { useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { createPortal } from "react-dom";

import {
  isWinteryTheme,
  particleCount,
  type SeasonalMotion,
  type SeasonalTheme,
} from "@/lib/seasonal-decor";
import { cn } from "@/lib/utils";

import { makePageRain, makePageSnow } from "./particles";
import { useSeasonalSync } from "./sync";

export type PageFxProps = { decor: { theme: SeasonalTheme; motion: SeasonalMotion } };

type Box = { left: number; top: number; width: number; height: number };

/**
 * Qatlam chegarasi: admin va rahbar layout'ida — o'zi aylanadigan `main` (sidebar'siz qism),
 * talaba sahifasida — sarlavhadan pastdagi butun ekran.
 */
function measure(anchor: HTMLElement): Box {
  const main = anchor.closest("main");
  const scrollable = main ? /(auto|scroll)/.test(getComputedStyle(main).overflowY) : false;
  if (main && scrollable) {
    const r = main.getBoundingClientRect();
    return { left: r.left, top: r.top, width: r.width, height: r.height };
  }
  const header = document.querySelector("header.sticky");
  const top = header ? Math.max(0, header.getBoundingClientRect().bottom) : 0;
  return { left: 0, top, width: window.innerWidth, height: Math.max(0, window.innerHeight - top) };
}

export default function PageFx({ decor }: PageFxProps) {
  useSeasonalSync();
  const anchorRef = useRef<HTMLSpanElement>(null);
  const [box, setBox] = useState<Box | null>(null);
  const [shown, setShown] = useState(false);

  useLayoutEffect(() => {
    const anchor = anchorRef.current;
    if (!anchor) return;
    const update = () => setBox(measure(anchor));
    update();
    const main = anchor.closest("main");
    const ro = new ResizeObserver(update);
    if (main) ro.observe(main);
    window.addEventListener("resize", update);
    const raf = requestAnimationFrame(() => setShown(true));
    return () => {
      ro.disconnect();
      window.removeEventListener("resize", update);
      cancelAnimationFrame(raf);
    };
  }, []);

  const phone = (box?.width ?? 0) < 768;
  const wintery = isWinteryTheme(decor.theme);
  const rain = decor.theme === "rain";
  const flakes = useMemo(
    () =>
      wintery ? makePageSnow(particleCount(phone ? 16 : 26, decor.motion), phone ? 16 : 26) : [],
    [wintery, phone, decor.motion],
  );
  const drops = useMemo(
    () => (rain ? makePageRain(particleCount(phone ? 26 : 44, decor.motion), phone ? 26 : 44) : []),
    [rain, phone, decor.motion],
  );

  // Bulutli mavzuda sahifa qatlami yo'q
  const style: CSSProperties | undefined = box
    ? { left: box.left, top: box.top, width: box.width, height: box.height, opacity: shown ? 1 : 0 }
    : undefined;
  return (
    <>
      <span ref={anchorRef} hidden />
      {box &&
        (wintery || rain) &&
        // Portal: sahifa o'tish animatsiyasidagi `transform` fixed qatlamni siljitmasin
        createPortal(
          <div
            className={cn("sd-page", decor.motion === "off" && "sd-still")}
            aria-hidden="true"
            style={{ ...style, transition: "opacity 1.4s ease-in-out" }}
          >
            {flakes.map((f, i) =>
              f.kind === "flake" ? (
                <svg
                  key={i}
                  className={cn("sd-psn", f.alt && "sd-b")}
                  width={f.size}
                  height={f.size}
                  viewBox="-7 -7 14 14"
                  style={{
                    left: `${f.left}%`,
                    animationDuration: `${f.duration}s`,
                    animationDelay: `${f.delay}s`,
                  }}
                >
                  <path
                    d="M0-6V6M-5.2-3 5.2 3M-5.2 3 5.2-3"
                    className="sd-psn-flake"
                    style={{ ["--sd-flake" as string]: f.color } as CSSProperties}
                    strokeWidth="1.4"
                    strokeLinecap="round"
                  />
                </svg>
              ) : (
                <i
                  key={i}
                  className={cn("sd-psn sd-psn-dot", f.alt && "sd-b")}
                  style={{
                    left: `${f.left}%`,
                    width: f.size,
                    height: f.size,
                    animationDuration: `${f.duration}s`,
                    animationDelay: `${f.delay}s`,
                  }}
                />
              ),
            )}
            {drops.map((d, i) => (
              <i
                key={i}
                className="sd-prd"
                style={{
                  left: `${d.left}%`,
                  height: d.height,
                  animationDuration: `${d.duration}s`,
                  animationDelay: `${d.delay}s`,
                }}
              />
            ))}
          </div>,
          document.body,
        )}
    </>
  );
}
