/** Yangi yil buyumlari — namunadagi o'z chizmalarimiz. */
import type { CSSProperties } from "react";

type Props = { style?: CSSProperties; className?: string };

/** Archa: chiroqlar navbatma-navbat yonadi, tepadagi yulduz yaltiraydi. 74×92 */
export function Archa({ style, className }: Props) {
  return (
    <svg
      className={className}
      width="74"
      height="92"
      viewBox="0 0 74 92"
      style={{ position: "absolute", overflow: "visible", ...style }}
    >
      <path d="M37 12 L57 40 H46 L63 63 H50 L69 88 H5 L24 63 H11 L28 40 H17 Z" fill="#047857" />
      <path
        d="M27 34 Q40 40 50 33 M20 56 Q38 64 55 55 M14 78 Q38 88 62 77"
        stroke="#FDE68A"
        strokeWidth="1.2"
        fill="none"
        opacity=".75"
        strokeDasharray="2 3"
      />
      <rect x="33" y="86" width="8" height="6" fill="#7C2D12" />
      <circle cx="37" cy="6" r="11" fill="#FDE68A" opacity=".25" className="sd-glw" />
      <path d="M37 0 l3 7 7 .5-5.5 4.5 2 7-6.5-4-6.5 4 2-7-5.5-4.5 7-.5z" fill="#FDE68A" />
      <circle className="sd-blink-bulb sd-d1" cx="31" cy="44" r="3" fill="#FBBF24" />
      <circle className="sd-blink-bulb sd-d3" cx="45" cy="50" r="3" fill="#F87171" />
      <circle className="sd-blink-bulb sd-d2" cx="24" cy="70" r="3" fill="#60A5FA" />
      <circle className="sd-blink-bulb" cx="52" cy="72" r="3" fill="#F472B6" />
      <circle className="sd-blink-bulb sd-d1" cx="37" cy="62" r="3" fill="#34D399" />
      <circle className="sd-blink-bulb sd-d3" cx="38" cy="28" r="2.6" fill="#F87171" />
    </svg>
  );
}

/** Sovg'alar: yashil quti sakraydi. 62×28 */
export function Gifts({ style }: Props) {
  return (
    <svg
      width="62"
      height="28"
      viewBox="0 0 62 28"
      style={{ position: "absolute", overflow: "visible", ...style }}
    >
      <g>
        <rect x="0" y="8" width="20" height="20" rx="2" fill="#EF4444" />
        <rect x="9" y="8" width="2.5" height="20" fill="#FDE68A" />
        <rect x="0" y="16" width="20" height="2.5" fill="#FDE68A" />
        <path d="M10 8 Q4 1 6 6 Q8 8 10 8 Q16 1 14 6 Q12 8 10 8" fill="#FDE68A" />
      </g>
      <g className="sd-hop">
        <rect x="38" y="4" width="22" height="24" rx="2" fill="#10B981" />
        <rect x="48" y="4" width="2.5" height="24" fill="#F8FAFC" />
        <rect x="38" y="13" width="22" height="2.5" fill="#F8FAFC" />
        <path d="M49 4 Q42 -4 45 2 Q47 4 49 4 Q56 -4 53 2 Q51 4 49 4" fill="#F8FAFC" />
      </g>
      <g>
        <rect x="19" y="14" width="17" height="14" rx="2" fill="#F59E0B" />
        <rect x="26.5" y="14" width="2.5" height="14" fill="#DC2626" />
        <rect x="19" y="20" width="17" height="2.5" fill="#DC2626" />
      </g>
    </svg>
  );
}

/** Bug'ular bilan oltin chana (banner bo'ylab uchib o'tadi). desk 182×38, phone 100×21 */
export function Sleigh({ width, height }: { width: number; height: number }) {
  return (
    <svg width={width} height={height} viewBox="-60 -4 182 38">
      <g fill="#FDE68A">
        <circle cx="-48" cy="22" r="1" opacity=".3" />
        <circle cx="-38" cy="17" r="1.3" opacity=".45" />
        <circle cx="-27" cy="23" r="1.1" opacity=".5" />
        <circle cx="-17" cy="18" r="1.5" opacity=".65" />
        <circle cx="-8" cy="21" r="1.3" opacity=".8" />
        <path d="M-50 21 Q-25 15 0 19" stroke="#FDE68A" strokeWidth="1" fill="none" opacity=".35" />
        <path d="M6 10 L34 10 Q40 10 40 18 L8 20 Z" />
        <path
          d="M2 26 L38 26 Q46 26 46 18"
          stroke="#FDE68A"
          strokeWidth="2"
          fill="none"
          strokeLinecap="round"
        />
        <path
          d="M2 26 Q-3 26 -1 21"
          stroke="#FDE68A"
          strokeWidth="2"
          fill="none"
          strokeLinecap="round"
        />
        <path d="M12 20 V26 M32 19 V26" stroke="#FDE68A" strokeWidth="1.5" />
        <rect x="9" y="3" width="12" height="9" rx="3" />
        <circle cx="15" cy="1" r="3.6" />
        <path d="M11.5 -1 Q15 -9 19 -1 Z" />
        <circle cx="29" cy="5" r="5.5" />
        <path d="M40 14 L72 11 L100 11" stroke="#FDE68A" strokeWidth=".9" fill="none" />
        <ellipse cx="68" cy="17" rx="9" ry="4.5" />
        <path d="M75 15 L79 10" stroke="#FDE68A" strokeWidth="3" strokeLinecap="round" />
        <circle cx="80" cy="9.5" r="3" />
        <path
          d="M79 7 l-2 -6 M81 7 l2 -6 M77.5 3 l-2.5 -1 M82.5 3 l2.5 -1"
          stroke="#FDE68A"
          strokeWidth="1.1"
          strokeLinecap="round"
        />
        <path
          d="M72 20 l5 6 M70 21 l2 7 M63 20 l-5 6 M65 21 l-2 7"
          stroke="#FDE68A"
          strokeWidth="1.5"
          strokeLinecap="round"
        />
        <ellipse cx="96" cy="15" rx="9" ry="4.5" />
        <path d="M103 13 L107 8" stroke="#FDE68A" strokeWidth="3" strokeLinecap="round" />
        <circle cx="108" cy="7.5" r="3" />
        <path
          d="M107 5 l-2 -6 M109 5 l2 -6 M105.5 1 l-2.5 -1 M110.5 1 l2.5 -1"
          stroke="#FDE68A"
          strokeWidth="1.1"
          strokeLinecap="round"
        />
        <path
          d="M100 18 l5 6 M98 19 l2 7 M91 18 l-5 6 M93 19 l-2 7"
          stroke="#FDE68A"
          strokeWidth="1.5"
          strokeLinecap="round"
        />
      </g>
    </svg>
  );
}

/** Ipda tebranuvchi o'yinchoq. `string` — ip uzunligi. */
export function Bauble({
  string,
  color,
  duration,
  delay,
  style,
}: {
  string: number;
  color: string;
  duration: number;
  delay: number;
  style: CSSProperties;
}) {
  const h = string + 16;
  const cy = string + 8;
  return (
    <svg
      className="sd-bb"
      width="14"
      height={h}
      viewBox={`0 0 14 ${h}`}
      style={{ animationDuration: `${duration}s`, animationDelay: `${delay}s`, ...style }}
    >
      <line x1="7" y1="0" x2="7" y2={string} stroke="#FDE68A" strokeWidth=".8" opacity=".8" />
      <rect x="5" y={string - 1} width="4" height="3" rx=".8" fill="#FBBF24" />
      <circle cx="7" cy={cy} r="6.5" fill={color} />
      <path
        d={`M1 ${cy} Q7 ${cy - 3} 13 ${cy}`}
        stroke="#fff"
        strokeWidth=".8"
        fill="none"
        opacity=".55"
      />
      <circle cx="4.8" cy={cy - 2.4} r="1.7" fill="#fff" opacity=".75" />
    </svg>
  );
}

/** Lenta («Bugungi davomat» kartasi burchagida). 34×22 */
export function Bow() {
  return (
    <svg
      width="34"
      height="22"
      viewBox="0 0 34 22"
      style={{ display: "block", overflow: "visible" }}
    >
      <path d="M17 9 Q6 -2 4 6 Q3 12 17 10 Z" fill="#DC2626" />
      <path d="M17 9 Q28 -2 30 6 Q31 12 17 10 Z" fill="#DC2626" />
      <path d="M15 10 L10 21 L13 19 L14.5 22 L17 11 Z" fill="#B91C1C" />
      <path d="M19 10 L24 21 L21 19 L19.5 22 L17 11 Z" fill="#B91C1C" />
      <circle cx="17" cy="9.6" r="3" fill="#EF4444" />
      <path
        d="M8 5 Q10 4 12 6"
        stroke="#FCA5A5"
        strokeWidth="1"
        fill="none"
        strokeLinecap="round"
      />
    </svg>
  );
}

/** Qorbobo qalpog'i (avatar, «Bosh sahifa» belgisi). Standart 24×18 */
export function Hat({ width = 24, height = 18 }: { width?: number; height?: number }) {
  return (
    <svg
      width={width}
      height={height}
      viewBox="0 0 24 18"
      style={{ display: "block", overflow: "visible" }}
    >
      <path d="M3 13 Q6 2 15 3 Q21 4 22 9 Q19 7 17 8 Q19 11 19 13 Z" fill="#DC2626" />
      <rect
        x="2"
        y="11.5"
        width="18"
        height="5"
        rx="2.5"
        fill="#F8FAFC"
        stroke="#E2E8F0"
        strokeWidth=".5"
      />
      <circle cx="22" cy="9.5" r="2.6" fill="#F8FAFC" stroke="#E2E8F0" strokeWidth=".5" />
    </svg>
  );
}

const FIREWORK_ANGLES = Array.from({ length: 12 }, (_, i) => i * 30);

/** Mushakbozlik (faqat desk): 12 nur va 12 uchqun. */
export function Firework({
  size,
  ray,
  dot,
  color,
  duration,
  delay,
  style,
}: {
  size: number;
  ray: number;
  dot: number;
  color: string;
  duration: number;
  delay: number;
  style: CSSProperties;
}) {
  const half = size / 2;
  return (
    <svg
      className="sd-fw"
      width={size}
      height={size}
      viewBox={`${-half} ${-half} ${size} ${size}`}
      style={{ animationDuration: `${duration}s`, animationDelay: `${delay}s`, ...style }}
    >
      <g stroke={color} strokeWidth="1.4" strokeLinecap="round" strokeDasharray="3 4">
        {FIREWORK_ANGLES.map((a) => (
          <path key={a} d={`M0 0 L0 ${-ray}`} transform={`rotate(${a})`} />
        ))}
      </g>
      <g fill={color}>
        {FIREWORK_ANGLES.map((a) => (
          <circle key={a} cx="0" cy={-dot} r="1.6" transform={`rotate(${a + 15})`} />
        ))}
      </g>
    </svg>
  );
}
