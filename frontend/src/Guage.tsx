interface GaugeProps {
  value: number; // 0-1
  label: string;
  colorVar: string; // CSS variable name, e.g. '--signal-running'
}

const RADIUS = 42;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

export function Gauge({ value, label, colorVar }: GaugeProps) {
  const clamped = Math.max(0, Math.min(1, value));
  const offset = CIRCUMFERENCE * (1 - clamped);
  const percent = Math.round(clamped * 100);

  return (
    <div className="gauge-wrap">
      <div className="gauge">
        <svg viewBox="0 0 100 100">
          <circle cx="50" cy="50" r={RADIUS} className="gauge-track" />
          <circle
            cx="50"
            cy="50"
            r={RADIUS}
            className="gauge-fill"
            style={{
              stroke: `var(${colorVar})`,
              strokeDasharray: CIRCUMFERENCE,
              strokeDashoffset: offset,
            }}
          />
        </svg>
        <div className="gauge-value">{percent}%</div>
      </div>
      <div className="gauge-lbl">{label}</div>
    </div>
  );
}