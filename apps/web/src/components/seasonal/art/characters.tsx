/**
 * Personajlar — namunadagi o'z chizmalarimiz (tashqi rasm/stiker/URL yo'q).
 * Hammasi `aria-hidden` qatlam ichida chiziladi.
 */
import type { CSSProperties } from "react";

type Props = { style?: CSSProperties; className?: string };

/** Qorbobo (desk sahnasi): qo'l silkitadi, hassa uchi yonadi. 70×100 */
export function Qorbobo({ style, className }: Props) {
  return (
    <svg
      className={className}
      width="70"
      height="100"
      viewBox="0 0 70 100"
      style={{ position: "absolute", overflow: "visible", ...style }}
    >
      <line
        x1="11"
        y1="30"
        x2="13"
        y2="99"
        stroke="#E2E8F0"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
      <circle cx="11" cy="27" r="9" fill="#FDE68A" opacity=".25" className="sd-glw" />
      <circle cx="11" cy="27" r="4.5" fill="#FDE68A" />
      <path d="M21 42 Q35 36 49 42 L61 97 Q35 100 9 97 Z" fill="#DC2626" />
      <path d="M9 92 Q35 96 61 92 L62 98 Q35 101 8 98 Z" fill="#F8FAFC" />
      <rect x="32.5" y="44" width="5" height="50" fill="#F8FAFC" />
      <rect x="17" y="62" width="36" height="4" rx="2" fill="#FBBF24" />
      <path
        d="M22 45 Q14 50 12 58"
        stroke="#DC2626"
        strokeWidth="8"
        strokeLinecap="round"
        fill="none"
      />
      <circle cx="12" cy="59" r="4.5" fill="#B91C1C" />
      <g className="sd-wave" style={{ transformOrigin: "48px 45px" }}>
        <path
          d="M48 45 Q57 38 60 28"
          stroke="#DC2626"
          strokeWidth="8"
          strokeLinecap="round"
          fill="none"
        />
        <rect
          x="55"
          y="29"
          width="10"
          height="3.5"
          rx="1.7"
          fill="#F8FAFC"
          transform="rotate(-25 60 30)"
        />
        <circle cx="60.5" cy="25.5" r="4.5" fill="#B91C1C" />
      </g>
      <circle cx="35" cy="27" r="9" fill="#FCD9BD" />
      <path d="M25 27 Q24 47 35 56 Q46 47 45 27 Q41 33 35 32 Q29 33 25 27 Z" fill="#F8FAFC" />
      <ellipse cx="31.5" cy="31" rx="4" ry="2" fill="#E2E8F0" />
      <ellipse cx="38.5" cy="31" rx="4" ry="2" fill="#E2E8F0" />
      <circle cx="35" cy="29.3" r="2" fill="#F9A8A8" />
      <circle cx="31.5" cy="25.6" r="1.1" fill="#1E293B" />
      <circle cx="38.5" cy="25.6" r="1.1" fill="#1E293B" />
      <path d="M25.5 22 Q26 9 35 9 Q44 9 44.5 22 Z" fill="#DC2626" />
      <rect x="24" y="19.5" width="22" height="5" rx="2.5" fill="#F8FAFC" />
    </svg>
  );
}

/** Qorqiz (desk sahnasi): qo'lidagi qor uchquni yaltiraydi. 56×90 */
export function Qorqiz({ style, className }: Props) {
  return (
    <svg
      className={className}
      width="56"
      height="90"
      viewBox="0 0 56 90"
      style={{ position: "absolute", overflow: "visible", ...style }}
    >
      <path
        d="M21 22 Q15 40 18 60"
        stroke="#FCD34D"
        strokeWidth="4.5"
        strokeLinecap="round"
        fill="none"
      />
      <circle cx="18" cy="61" r="2.6" fill="#3B82F6" />
      <path d="M18 38 Q28 33 38 38 L48 88 Q28 91 8 88 Z" fill="#60A5FA" />
      <path d="M8 84 Q28 88 48 84 L49 89 Q28 92 7 89 Z" fill="#F8FAFC" />
      <rect x="26" y="40" width="4" height="46" fill="#F8FAFC" />
      <path
        d="M19 41 Q13 50 14 58"
        stroke="#60A5FA"
        strokeWidth="6.5"
        strokeLinecap="round"
        fill="none"
      />
      <circle cx="14" cy="59" r="3.4" fill="#FCD9BD" />
      <g className="sd-wave" style={{ transformOrigin: "37px 41px", animationDuration: "2.1s" }}>
        <path
          d="M37 41 Q45 36 47 28"
          stroke="#60A5FA"
          strokeWidth="6.5"
          strokeLinecap="round"
          fill="none"
        />
        <circle cx="47.5" cy="26" r="3.4" fill="#FCD9BD" />
        <g transform="translate(49 17)">
          <circle r="7" fill="#E0F2FE" opacity=".3" className="sd-glw" />
          <path
            d="M0-5.5V5.5M-4.8-2.75 4.8 2.75M-4.8 2.75 4.8-2.75"
            stroke="#F0F9FF"
            strokeWidth="1.4"
            strokeLinecap="round"
          />
        </g>
      </g>
      <circle cx="28" cy="23" r="8" fill="#FCD9BD" />
      <path d="M19 22 Q19 7 28 6 Q37 7 37 22 Q28 16 19 22 Z" fill="#2563EB" />
      <path
        d="M19.5 21.5 Q28 16 36.5 21.5"
        stroke="#F8FAFC"
        strokeWidth="3"
        strokeLinecap="round"
        fill="none"
      />
      <circle cx="28" cy="11" r="1.6" fill="#FDE68A" className="sd-glw" />
      <circle cx="25" cy="24" r="1" fill="#1E293B" />
      <circle cx="31" cy="24" r="1" fill="#1E293B" />
      <circle cx="23.5" cy="27" r="1.6" fill="#FDA4AF" opacity=".7" />
      <circle cx="32.5" cy="27" r="1.6" fill="#FDA4AF" opacity=".7" />
      <path
        d="M25.8 27.6 Q28 29.4 30.2 27.6"
        stroke="#9F1239"
        strokeWidth=".9"
        fill="none"
        strokeLinecap="round"
      />
    </svg>
  );
}

/** Telefonda qor ichidan mo'ralovchi Qorbobo (taxtachasi alohida). 44×46 */
export function PeekQorbobo() {
  return (
    <svg width="44" height="46" viewBox="0 0 44 46" style={{ display: "block" }}>
      <g className="sd-wave" style={{ transformOrigin: "36px 44px" }}>
        <path
          d="M36 46 Q40 36 39 28"
          stroke="#DC2626"
          strokeWidth="6"
          strokeLinecap="round"
          fill="none"
        />
        <circle cx="39" cy="26" r="3.6" fill="#B91C1C" />
      </g>
      <circle cx="20" cy="24" r="10" fill="#FCD9BD" />
      <path d="M9 24 Q8 44 20 52 Q32 44 31 24 Q26 31 20 30 Q14 31 9 24 Z" fill="#F8FAFC" />
      <ellipse cx="16" cy="28.5" rx="4.2" ry="2" fill="#E2E8F0" />
      <ellipse cx="24" cy="28.5" rx="4.2" ry="2" fill="#E2E8F0" />
      <circle cx="20" cy="26.6" r="2.1" fill="#F9A8A8" />
      <circle cx="16" cy="22.6" r="1.2" fill="#1E293B" />
      <circle cx="24" cy="22.6" r="1.2" fill="#1E293B" />
      <path d="M9.5 19 Q10 4 20 4 Q30 4 30.5 19 Z" fill="#DC2626" />
      <rect x="8" y="16.5" width="24" height="5.5" rx="2.7" fill="#F8FAFC" />
    </svg>
  );
}

/** Pastki menyu ustida yurib o'tuvchi qopli Qorbobo. 40×46 */
export function WalkingQorbobo() {
  return (
    <svg
      width="40"
      height="46"
      viewBox="0 0 40 46"
      style={{ display: "block", overflow: "visible" }}
    >
      <circle cx="30" cy="22" r="9" fill="#92400E" />
      <path d="M27 13.5 Q30 11 33 13.5" stroke="#FBBF24" strokeWidth="2" fill="none" />
      <g className="sd-leg" style={{ transformOrigin: "17px 35px" }}>
        <rect x="15" y="34" width="4.6" height="8" rx="2" fill="#7F1D1D" />
        <ellipse cx="16" cy="42.6" rx="4" ry="2.2" fill="#1E293B" />
      </g>
      <g className="sd-leg sd-b" style={{ transformOrigin: "21px 35px" }}>
        <rect x="19.5" y="34" width="4.6" height="8" rx="2" fill="#991B1B" />
        <ellipse cx="20.5" cy="42.6" rx="4" ry="2.2" fill="#0F172A" />
      </g>
      <path d="M10 18 Q18 13 26 18 L29 37 Q18 40 7 37 Z" fill="#DC2626" />
      <path d="M7 34.5 Q18 37.5 29 34.5 L29.4 38 Q18 41 6.6 38 Z" fill="#F8FAFC" />
      <rect x="9" y="26" width="19" height="2.6" rx="1.3" fill="#FBBF24" />
      <g className="sd-wave" style={{ transformOrigin: "12px 20px", animationDuration: ".9s" }}>
        <path
          d="M12 20 Q6 17 4 12"
          stroke="#DC2626"
          strokeWidth="4.5"
          strokeLinecap="round"
          fill="none"
        />
        <circle cx="3.6" cy="11" r="2.6" fill="#B91C1C" />
      </g>
      <circle cx="16" cy="12" r="6" fill="#FCD9BD" />
      <path d="M10 12 Q9 24 15 27 Q21 24 21 12 Q18 16 15 15.5 Q12 16 10 12 Z" fill="#F8FAFC" />
      <circle cx="12" cy="13.6" r="1.4" fill="#F9A8A8" />
      <circle cx="13.6" cy="10.6" r=".8" fill="#1E293B" />
      <path d="M9.5 9 Q12 0 20 4 Q22 6 22 9 Z" fill="#DC2626" />
      <rect x="9" y="7.5" width="13.5" height="3.5" rx="1.7" fill="#F8FAFC" />
      <circle cx="21.6" cy="2.6" r="1.9" fill="#F8FAFC" />
    </svg>
  );
}

/** Qorbola: qo'l silkitadi va ko'z qisadi. 26×30 (viewBox 34×40) */
export function Snowman() {
  return (
    <svg
      width="26"
      height="30"
      viewBox="0 0 34 40"
      style={{ display: "block", overflow: "visible" }}
    >
      <path d="M8 22 L1 16" stroke="#92400E" strokeWidth="1.6" strokeLinecap="round" />
      <path
        d="M2.5 17.5 L0 17 M3 18 L2.6 20.5"
        stroke="#92400E"
        strokeWidth="1.1"
        strokeLinecap="round"
      />
      <g className="sd-wave" style={{ transformOrigin: "26px 22px", animationDuration: "1.2s" }}>
        <path d="M26 22 L33 14" stroke="#92400E" strokeWidth="1.6" strokeLinecap="round" />
        <path
          d="M31.5 15.6 L34 15 M31 16.4 L31.6 18.8"
          stroke="#92400E"
          strokeWidth="1.1"
          strokeLinecap="round"
        />
      </g>
      <circle cx="17" cy="30" r="10" fill="#FFFFFF" stroke="#CBD5E1" strokeWidth="1" />
      <path
        d="M10 35 Q17 41 25 34"
        stroke="#E2E8F0"
        strokeWidth="2.4"
        fill="none"
        strokeLinecap="round"
      />
      <circle cx="17" cy="26.5" r="1.1" fill="#475569" />
      <circle cx="17" cy="31" r="1.1" fill="#475569" />
      <circle cx="17" cy="14.5" r="7" fill="#FFFFFF" stroke="#CBD5E1" strokeWidth="1" />
      <path d="M10.5 19.5 Q17 23 23.5 19.5 L23.5 22 Q17 25.4 10.5 22 Z" fill="#DC2626" />
      <path d="M20 21.5 L22.5 27 L19.5 27 Z" fill="#B91C1C" />
      <g className="sd-blink">
        <circle cx="14.6" cy="13" r=".95" fill="#1E293B" />
        <circle cx="19.4" cy="13" r=".95" fill="#1E293B" />
      </g>
      <path d="M17 14.5 L23.5 15.6 L17 16.4 Z" fill="#F97316" />
      <path
        d="M14.2 17.6 Q17 19.2 19.8 17.6"
        stroke="#475569"
        strokeWidth=".8"
        fill="none"
        strokeLinecap="round"
        strokeDasharray=".8 1.2"
      />
      <path d="M10 9.5 Q11 2.5 17 2.5 Q23 2.5 24 9.5 Z" fill="#2563EB" />
      <rect x="9.4" y="8" width="15.2" height="3" rx="1.5" fill="#F8FAFC" />
      <circle cx="17" cy="2" r="2" fill="#F8FAFC" />
    </svg>
  );
}
