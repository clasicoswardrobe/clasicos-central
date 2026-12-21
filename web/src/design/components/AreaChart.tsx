import { useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { t } from "../../i18n";
import s from "./chart.module.css";

export interface ChartPoint {
  /** Axis and tooltip label, e.g. "3 pm" or "Mon 21". */
  label: string;
  value: number;
}

interface Props {
  /** What the chart shows; its accessible name and the table caption. */
  label: string;
  points: ChartPoint[];
  /** The value as it appears in the tooltip and the table ("₹4,200.00"). */
  format: (v: number) => string;
  /** The value as an axis tick ("₹4,000", "₹20K"). */
  tick: (v: number) => string;
  /** Show every nth x label; the rest stay in the tooltip and the table. */
  xEvery?: number;
  height?: number;
  /** A point to mark while nothing is hovered, e.g. the busiest hour, with its own label. */
  callout?: { index: number; text: string };
}

/** Round the top of the scale up to 1, 2, 2.5 or 5 × 10ⁿ so the gridlines land on clean numbers. */
export function niceMax(max: number): number {
  if (max <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(max));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= max) return m * p;
  return 10 * p;
}

const PAD = { top: 16, right: 16, bottom: 28, left: 56 };

/**
 * A smooth line through the points that never overshoots them (monotone cubic, Fritsch–Carlson),
 * so a quiet hour never dips below zero and a peak is never drawn higher than it was.
 */
export function smoothPath(xs: number[], ys: number[]): string {
  const n = xs.length;
  if (n === 0) return "";
  if (n < 3) return xs.map((x, i) => `${i ? "L" : "M"}${x.toFixed(1)},${ys[i]!.toFixed(1)}`).join("");
  const d = xs.slice(1).map((x, i) => (ys[i + 1]! - ys[i]!) / (x - xs[i]!));
  const m = xs.map((_, i) => (i === 0 ? d[0]! : i === n - 1 ? d[n - 2]! : d[i - 1]! * d[i]! <= 0 ? 0 : (d[i - 1]! + d[i]!) / 2));
  for (let i = 0; i < n - 1; i++) {
    if (d[i] === 0) {
      m[i] = 0;
      m[i + 1] = 0;
      continue;
    }
    const a = m[i]! / d[i]!;
    const b = m[i + 1]! / d[i]!;
    const h = a * a + b * b;
    if (h > 9) {
      const k = 3 / Math.sqrt(h);
      m[i] = k * a * d[i]!;
      m[i + 1] = k * b * d[i]!;
    }
  }
  let out = `M${xs[0]!.toFixed(1)},${ys[0]!.toFixed(1)}`;
  for (let i = 0; i < n - 1; i++) {
    const dx = (xs[i + 1]! - xs[i]!) / 3;
    out += `C${(xs[i]! + dx).toFixed(1)},${(ys[i]! + m[i]! * dx).toFixed(1)} ${(xs[i + 1]! - dx).toFixed(1)},${(ys[i + 1]! - m[i + 1]! * dx).toFixed(1)} ${xs[i + 1]!.toFixed(1)},${ys[i + 1]!.toFixed(1)}`;
  }
  return out;
}

/**
 * One series over time: a 2 px line over a 10% wash, solid hairline gridlines, and a crosshair
 * with a tooltip that follows the pointer or the arrow keys. A table of the same figures sits
 * under "Show figures", so nothing depends on seeing or pointing at the chart.
 */
export function AreaChart({ label, points, format, tick, xEvery = 1, height = 260, callout }: Props) {
  const wrap = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(600);
  const [active, setActive] = useState<number | null>(null);
  const tableId = useId();
  useLayoutEffect(() => {
    const el = wrap.current;
    if (!el) return;
    setWidth(el.clientWidth || 600);
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(([e]) => e && setWidth(Math.max(240, e.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  useEffect(() => setActive(null), [points]);

  const n = points.length;
  const max = niceMax(Math.max(0, ...points.map((p) => p.value)));
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * max);
  const iw = width - PAD.left - PAD.right;
  const ih = height - PAD.top - PAD.bottom;
  const x = (i: number) => PAD.left + (n <= 1 ? iw / 2 : (i * iw) / (n - 1));
  const y = (v: number) => PAD.top + ih - (v / max) * ih;
  const line = smoothPath(points.map((_, i) => x(i)), points.map((p) => y(p.value)));
  const area = n ? `${line}L${x(n - 1).toFixed(1)},${y(0)}L${x(0).toFixed(1)},${y(0)}Z` : "";

  const nearest = (e: PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * width;
    const i = n <= 1 ? 0 : Math.round(((px - PAD.left) / iw) * (n - 1));
    setActive(Math.min(n - 1, Math.max(0, i)));
  };
  const onKey = (e: KeyboardEvent) => {
    if (!n) return;
    const go = (i: number) => {
      e.preventDefault();
      setActive(Math.min(n - 1, Math.max(0, i)));
    };
    if (e.key === "ArrowRight") go((active ?? -1) + 1);
    else if (e.key === "ArrowLeft") go((active ?? n) - 1);
    else if (e.key === "Home") go(0);
    else if (e.key === "End") go(n - 1);
    else if (e.key === "Escape") setActive(null);
  };
  const a = active !== null ? points[active] : undefined;
  const tipLeft = active !== null ? Math.min(Math.max(x(active), 70), width - 70) : 0;
  const mark = active === null && callout && points[callout.index] ? callout : null;
  const markLeft = mark ? Math.min(Math.max(x(mark.index), 110), width - 110) : 0;

  return (
    <div className={s.chart}>
      <div ref={wrap} className={s.plot} style={{ height }}>
        <svg width={width} height={height} role="img" aria-label={label} aria-describedby={tableId} tabIndex={0}
          className={s.svg} onPointerMove={nearest} onPointerDown={nearest} onPointerLeave={() => setActive(null)}
          onKeyDown={onKey} onBlur={() => setActive(null)}>
          {ticks.map((v) => (
            <g key={v}>
              <line x1={PAD.left} x2={width - PAD.right} y1={y(v)} y2={y(v)} className={s.grid} />
              <text x={PAD.left - 8} y={y(v)} className={s.yTick} dominantBaseline="middle" textAnchor="end">
                {tick(v)}
              </text>
            </g>
          ))}
          {points.map((p, i) =>
            i % xEvery === 0 || i === n - 1 ? (
              <text key={i} x={x(i)} y={height - 8} className={s.xTick} textAnchor={i === 0 ? "start" : i === n - 1 ? "end" : "middle"}>
                {p.label}
              </text>
            ) : null,
          )}
          <path d={area} className={s.area} />
          <path d={line} className={s.line} />
          {mark && (
            <g>
              <line x1={x(mark.index)} x2={x(mark.index)} y1={y(points[mark.index]!.value)} y2={y(0)} className={s.crosshair} />
              <circle cx={x(mark.index)} cy={y(points[mark.index]!.value)} r={5} className={s.marker} />
            </g>
          )}
          {a && active !== null && (
            <g>
              <line x1={x(active)} x2={x(active)} y1={PAD.top} y2={y(0)} className={s.crosshair} />
              <circle cx={x(active)} cy={y(a.value)} r={5} className={s.marker} />
            </g>
          )}
        </svg>
        {mark && (
          <div className={`${s.tooltip} ${s.callout}`} style={{ left: markLeft }} aria-hidden="true">
            <strong>{mark.text}</strong>
          </div>
        )}
        {a && (
          <div className={s.tooltip} style={{ left: tipLeft }} aria-live="polite">
            <span className={s.tipLabel}>{a.label}</span>
            <strong>{format(a.value)}</strong>
          </div>
        )}
      </div>
      <details className={s.details}>
        <summary>{t("chart.show_figures")}</summary>
        <table id={tableId} className={s.table}>
          <caption className="visually-hidden">{label}</caption>
          <tbody>
            {points.map((p, i) => (
              <tr key={i}>
                <th scope="row">{p.label}</th>
                <td>{format(p.value)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}
