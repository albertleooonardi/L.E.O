import { useId } from "react";

const COLOR = {
  espresso: "#3d1c10",
  crema: "#a5622f",
  water: "#8a5233",
  milk: "#f0dcc0",
  foam: "#fffaf1",
  chocolate: "#6b2f1f",
  brew: "#54291a",
  latte: "#c58f62",
};
type Layer = keyof typeof COLOR;

// What is in each glass, bottom to top, as a share of the glass height.
const DRINKS: Record<string, { layers: [Layer, number][]; ice?: boolean }> = {
  espresso: { layers: [["espresso", 0.24], ["crema", 0.06]] },
  macchiato: { layers: [["espresso", 0.26], ["foam", 0.13]] },
  americano: { layers: [["espresso", 0.26], ["water", 0.5]] },
  cappuccino: { layers: [["espresso", 0.27], ["milk", 0.27], ["foam", 0.27]] },
  latte: { layers: [["espresso", 0.22], ["milk", 0.54], ["foam", 0.1]] },
  "flat-white": { layers: [["espresso", 0.34], ["milk", 0.32], ["foam", 0.05]] },
  mocha: { layers: [["chocolate", 0.17], ["espresso", 0.22], ["milk", 0.35], ["foam", 0.12]] },
  "cold-brew": { layers: [["brew", 0.82]], ice: true },
  "iced-latte": { layers: [["milk", 0.44], ["latte", 0.16], ["espresso", 0.24]], ice: true },
};
const OTHER = { layers: [["water", 0.7]] as [Layer, number][] };

const TOP = 4;
const HEIGHT = 92;

/** A drink as a cross-section of its glass. An unmade drink is an empty glass. */
export function Glass({ slug, full = true, className = "" }: { slug: string; full?: boolean; className?: string }) {
  const clip = useId();
  const drink = DRINKS[slug] ?? OTHER;
  const ice = "ice" in drink && drink.ice;
  let y = TOP + HEIGHT;
  return (
    <svg viewBox="0 0 72 100" className={className} aria-hidden="true">
      <clipPath id={clip}>
        <path d="M7 4h58l-8 88q-.4 4-4.4 4H19.4q-4 0-4.4-4z" />
      </clipPath>
      <g clipPath={`url(#${clip})`}>
        <rect width="72" height="100" fill="#fff" opacity={full ? 0.75 : 0.45} />
        <g className="pour" style={{ clipPath: full ? "inset(0 0 0 0)" : "inset(100% 0 0 0)" }}>
          {drink.layers.map(([layer, share], i) => {
            const h = share * HEIGHT;
            y -= h;
            return <rect key={i} y={y} width="72" height={h + 0.5} fill={COLOR[layer]} />;
          })}
          {ice && (
            <g fill="#fff" fillOpacity=".38" stroke="#fff" strokeOpacity=".6">
              <rect x="19" y="24" width="16" height="16" rx="3" transform="rotate(-12 27 32)" />
              <rect x="37" y="30" width="16" height="16" rx="3" transform="rotate(17 45 38)" />
              <rect x="24" y="47" width="15" height="15" rx="3" transform="rotate(8 31 54)" />
            </g>
          )}
        </g>
      </g>
      <path
        d="M7 4h58l-8 88q-.4 4-4.4 4H19.4q-4 0-4.4-4z"
        fill="none"
        stroke="var(--color-ink)"
        strokeWidth="2.5"
        strokeLinejoin="round"
        strokeDasharray={full ? undefined : "5 4"}
      />
    </svg>
  );
}
