import { memo } from "react";

// Layered curves form a ribbon. Only the two groups move, not each line.
export default memo(function Wave({ compact = false }: { compact?: boolean }) {
  return (
    <svg
      aria-hidden="true"
      className={compact ? "wave wave-compact" : "wave wave-hero"}
      viewBox="0 0 1440 520"
      preserveAspectRatio={compact ? "xMidYMid meet" : "none"}
      fill="none"
      stroke="currentColor"
    >
      {[0, 1].map((layer) => (
        <g key={layer} className={layer ? "wave-back" : "wave-front"}>
          {Array.from({ length: 38 }, (_, index) => {
            const t = index / 37;
            const height = layer ? 490 - 310 * t : 40 + 400 * t;
            return (
              <path
                key={index}
                opacity={0.18 + 0.65 * t}
                strokeWidth={compact ? 2 : 0.8}
                d={`M-80 ${height} C100 ${550 - 480 * t} 230 ${-130 + 390 * t} 420 ${190 + 120 * t}
                    S735 ${480 - 430 * t} 970 ${310 - 90 * t}
                    S1260 ${590 - 660 * t} 1520 ${100 + 370 * t}`}
              />
            );
          })}
        </g>
      ))}
    </svg>
  );
});
