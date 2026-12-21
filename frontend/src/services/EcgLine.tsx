import React from "react";

interface Props {
  activeIncident: boolean;
}

const CALM = "M0,16 L10,16 L14,10 L18,22 L22,16 L32,16 L36,14 L40,18 L44,16 L120,16";
const JAGGED = "M0,16 L6,16 L8,4 L10,28 L12,6 L14,26 L16,16 L22,16 L24,2 L26,30 L28,16 L34,16 L36,8 L38,24 L40,16 L120,16";

export function EcgLine({ activeIncident }: Props): React.ReactElement {
  const color = activeIncident ? "var(--color-flare)" : "var(--color-mint)";
  const d = activeIncident ? JAGGED : CALM;
  return (
    <svg
      viewBox="0 0 120 32"
      className="w-full h-8"
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      <path
        d={d}
        fill="none"
        stroke={color}
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeDasharray="240"
        style={{ animation: "ecg-scroll 2s linear infinite" }}
      />
    </svg>
  );
}