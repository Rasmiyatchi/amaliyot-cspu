/**
 * Talaba panelining kengaytirilgan bezagi (C1–C9) — lazy o'rovchilar. Shart bajarilmasa
 * (bezak o'chiq, rol/qamrov boshqa, mavzu mos emas) null qaytadi va chunk yuklanmaydi.
 */
import { lazy, Suspense, type ReactNode } from "react";

import {
  hasNewYearExtras,
  hasWinteryExtras,
  type ResolvedSeasonalDecor,
} from "@/lib/seasonal-decor";

type Decor = ResolvedSeasonalDecor | null;

const load = () => import("./student");
const HeaderIcicles = lazy(() => load().then((m) => ({ default: m.HeaderIcicles })));
const AvatarHat = lazy(() => load().then((m) => ({ default: m.AvatarHat })));
const NavDecor = lazy(() => load().then((m) => ({ default: m.NavDecor })));
const NavHomeHat = lazy(() => load().then((m) => ({ default: m.NavHomeHat })));
const ProgressCane = lazy(() => load().then((m) => ({ default: m.ProgressCane })));
const ProgressSled = lazy(() => load().then((m) => ({ default: m.ProgressSled })));
const CardSnowCap = lazy(() => load().then((m) => ({ default: m.CardSnowCap })));
const CardSnowman = lazy(() => load().then((m) => ({ default: m.CardSnowman })));
const CardBow = lazy(() => load().then((m) => ({ default: m.CardBow })));
const StepOrnament = lazy(() => load().then((m) => ({ default: m.StepOrnament })));
const CheckInBurst = lazy(() => load().then((m) => ({ default: m.CheckInBurst })));

function Slot({ children }: { children: ReactNode }) {
  return <Suspense fallback={null}>{children}</Suspense>;
}

/** C1 — sarlavha pastidagi sumalaklar (qishki). */
export function SeasonalHeaderIcicles({ decor }: { decor: Decor }) {
  if (!hasWinteryExtras(decor)) return null;
  return (
    <Slot>
      <HeaderIcicles motion={decor.motion} />
    </Slot>
  );
}

/** C2 — avatar qalpog'i (Yangi yil). */
export function SeasonalAvatarHat({ decor }: { decor: Decor }) {
  if (!hasNewYearExtras(decor)) return null;
  return (
    <Slot>
      <AvatarHat />
    </Slot>
  );
}

/** C9 — pastki menyu: qor uyumi (qishki) va yurib o'tuvchi Qorbobo (Yangi yil). */
export function SeasonalNavDecor({ decor }: { decor: Decor }) {
  if (!hasWinteryExtras(decor)) return null;
  return (
    <Slot>
      <NavDecor motion={decor.motion} drift walker={decor.theme === "newyear"} />
    </Slot>
  );
}

/** C9 — «Bosh sahifa» belgisidagi qalpoq (Yangi yil). */
export function SeasonalNavHomeHat({ decor }: { decor: Decor }) {
  if (!hasNewYearExtras(decor)) return null;
  return (
    <Slot>
      <NavHomeHat />
    </Slot>
  );
}

/** C3 — to'lgan qism ustidagi konfet tayoqchasi chiziqlari (Yangi yil). */
export function SeasonalProgressCane({ decor }: { decor: Decor }) {
  if (!hasNewYearExtras(decor)) return null;
  return (
    <Slot>
      <ProgressCane motion={decor.motion} />
    </Slot>
  );
}

/** C3 — progressdagi chana (Yangi yil). */
export function SeasonalProgressSled({ decor, percent }: { decor: Decor; percent: number }) {
  if (!hasNewYearExtras(decor)) return null;
  return (
    <Slot>
      <ProgressSled percent={percent} motion={decor.motion} />
    </Slot>
  );
}

/** C4 — kartadagi qor qalpog'i (qishki). Karta `relative` bo'lishi kerak. */
export function SeasonalSnowCap({ decor, seed }: { decor: Decor; seed: number }) {
  if (!hasWinteryExtras(decor)) return null;
  return (
    <Slot>
      <CardSnowCap seed={seed} />
    </Slot>
  );
}

/** C5 — «Joriy bosqich» kartasidagi qorbola (qishki). */
export function SeasonalSnowman({ decor }: { decor: Decor }) {
  if (!hasWinteryExtras(decor)) return null;
  return (
    <Slot>
      <CardSnowman motion={decor.motion} />
    </Slot>
  );
}

/** C7 — «Bugungi davomat» kartasidagi lenta (Yangi yil). */
export function SeasonalBow({ decor }: { decor: Decor }) {
  if (!hasNewYearExtras(decor)) return null;
  return (
    <Slot>
      <CardBow />
    </Slot>
  );
}

/** C6 — joriy bosqich o'yinchog'i (Yangi yil). `StepBubble` `relative` bo'lishi kerak. */
export function SeasonalStepOrnament({ decor }: { decor: Decor }) {
  if (!hasNewYearExtras(decor)) return null;
  return (
    <Slot>
      <StepOrnament motion={decor.motion} />
    </Slot>
  );
}

/** C8 — «Kelish» uchqunlari (Yangi yil). Karta ichida oxirgi bola sifatida. */
export function SeasonalCheckInBurst({ decor }: { decor: Decor }) {
  if (!hasNewYearExtras(decor)) return null;
  return (
    <Slot>
      <CheckInBurst />
    </Slot>
  );
}
