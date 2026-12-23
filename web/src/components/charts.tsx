// Hand-rolled SVG charts: thin marks, one y-axis, crosshair + tooltip, legend for
// >= 2 series plus direct end labels. Every chart sits next to a table view.
import { useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";

function useWidth<T extends HTMLElement>(): [React.RefObject<T | null>, number] {
  const ref = useRef<T | null>(null);
  const [w, setW] = useState(640);
  useLayoutEffect(() => {
    if (!ref.current) return;
    setW(Math.max(280, ref.current.clientWidth)); // measure before first paint
    const ro = new ResizeObserver(([e]) => setW(Math.max(280, e.contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

function niceTicks(lo: number, hi: number, n = 5): number[] {
  const span = hi - lo || 1;
  const step0 = span / n;
  const mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => span / s <= n) ?? step0;
  const out: number[] = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-12; v += step) out.push(+v.toFixed(10));
  return out;
}

function dateTicks(dates: string[], n: number): number[] {
  if (dates.length < 2) return [0];
  const k = Math.max(1, Math.round((dates.length - 1) / n));
  const out: number[] = [];
  for (let i = 0; i < dates.length; i += k) out.push(i);
  return out;
}

const shortDate = (d: string, span: number) =>
  span > 400
    ? d.slice(0, 4)
    : new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });

type Tip = { x: number; y: number; content: ReactNode } | null;

function Tooltip({ tip, width }: { tip: Tip; width: number }) {
  if (!tip) return null;
  const left = tip.x > width - 180 ? tip.x - 170 : tip.x + 12;
  return (
    <div className="tooltip" style={{ left, top: Math.max(0, tip.y - 10) }} role="status">
      {tip.content}
    </div>
  );
}

export type Series = { key: string; label: string; color: string; values: (number | null)[] };

export function LineChart({
  dates,
  series,
  format,
  height = 280,
  log = false,
  zeroLine = false,
  title,
}: {
  dates: string[];
  series: Series[];
  format: (v: number) => string;
  height?: number;
  log?: boolean;
  zeroLine?: boolean;
  title: string;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const endLabels = series.length > 1 && width >= 520; // legend always names series
  const m = { l: 56, r: endLabels ? 92 : 16, t: 8, b: 26 };
  const iw = width - m.l - m.r;
  const ih = height - m.t - m.b;
  const tf = (v: number) => (log ? Math.log10(v) : v);
  const { lo, hi } = useMemo(() => {
    const all = series.flatMap((s) =>
      s.values.filter((v): v is number => v != null && (!log || v > 0)).map(tf),
    );
    if (all.length === 0) return { lo: 0, hi: 1 };
    let lo = Math.min(...all);
    let hi = Math.max(...all);
    if (zeroLine) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
    const pad = (hi - lo) * 0.05 || 1;
    return { lo: lo - pad, hi: hi + pad };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [series, log, zeroLine]);
  const x = (i: number) => m.l + (dates.length > 1 ? (i / (dates.length - 1)) * iw : iw / 2);
  const y = (v: number) => m.t + ih - ((tf(v) - lo) / (hi - lo)) * ih;
  const ticks = log
    ? niceTicks(10 ** lo, 10 ** hi, 4).filter((v) => v > 0)
    : niceTicks(lo, hi, 5);
  const path = (vals: (number | null)[]) => {
    let d = "";
    let pen = false;
    vals.forEach((v, i) => {
      if (v == null || (log && v <= 0)) { pen = false; return; }
      d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
      pen = true;
    });
    return d;
  };
  const onMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - r.left) * width) / r.width;
    const i = Math.round(((px - m.l) / iw) * (dates.length - 1));
    setHover(i >= 0 && i < dates.length ? i : null);
  };
  const tip: Tip =
    hover == null
      ? null
      : {
          x: x(hover),
          y: m.t,
          content: (
            <>
              <div style={{ marginBottom: 4 }}>{dates[hover]}</div>
              {series.map((s) => (
                <div className="row" key={s.key}>
                  <span><span className="key" style={{ background: s.color }} />{s.label}</span>
                  <strong>{s.values[hover] == null ? "–" : format(s.values[hover] as number)}</strong>
                </div>
              ))}
            </>
          ),
        };
  const span = dates.length;
  return (
    <div className="chart" ref={ref}>
      {series.length > 1 && (
        <div className="legend">
          {series.map((s) => (
            <span key={s.key}><span className="key" style={{ background: s.color }} />{s.label}</span>
          ))}
        </div>
      )}
      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={title}
        onPointerMove={onMove}
        onPointerLeave={() => setHover(null)}
      >
        {ticks.map((t) => (
          <g key={t}>
            <line x1={m.l} x2={m.l + iw} y1={y(t)} y2={y(t)} stroke="var(--grid)" />
            <text x={m.l - 6} y={y(t) + 4} textAnchor="end">{format(t)}</text>
          </g>
        ))}
        {zeroLine && !log && <line x1={m.l} x2={m.l + iw} y1={y(0)} y2={y(0)} stroke="var(--axis)" />}
        {dateTicks(dates, Math.max(2, Math.floor(iw / 90))).map((i) => (
          <text key={i} x={x(i)} y={height - 6} textAnchor="middle">{shortDate(dates[i], span)}</text>
        ))}
        {series.map((s) => (
          <path key={s.key} d={path(s.values)} fill="none" stroke={s.color} strokeWidth={2} strokeLinejoin="round" />
        ))}
        {endLabels &&
          series.map((s) => {
            const last = [...s.values].reverse().find((v) => v != null);
            return last == null ? null : (
              <text key={s.key} x={m.l + iw + 6} y={y(last) + 4} style={{ fill: "var(--ink)" }}>
                {s.label}
              </text>
            );
          })}
        {hover != null && (
          <>
            <line x1={x(hover)} x2={x(hover)} y1={m.t} y2={m.t + ih} stroke="var(--axis)" />
            {series.map((s) =>
              s.values[hover] == null ? null : (
                <circle key={s.key} cx={x(hover)} cy={y(s.values[hover] as number)} r={4}
                  fill={s.color} stroke="var(--surface)" strokeWidth={2} />
              ),
            )}
          </>
        )}
      </svg>
      <Tooltip tip={tip} width={width} />
    </div>
  );
}

// 80 % range as a band; actual returns as dots. Inside = small filled ink dot;
// outside = larger hollow orange ring (shape and colour both carry "miss").
export function BandChart({ rows, height = 300 }: { rows: [string, number | null, number | null, number | null][]; height?: number }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const m = { l: 52, r: 12, t: 8, b: 26 };
  const iw = width - m.l - m.r;
  const ih = height - m.t - m.b;
  const vals = rows.flatMap((r) => [r[1], r[2], r[3]]).filter((v): v is number => v != null);
  const ext = vals.length > 0 ? Math.max(...vals.map(Math.abs)) * 1.05 || 0.05 : 0.05;
  const x = (i: number) => m.l + (rows.length > 1 ? (i / (rows.length - 1)) * iw : 0);
  const y = (v: number) => m.t + ih / 2 - (v / ext) * (ih / 2);
  const bandPaths: string[] = [];
  let seg: number[] = [];
  const flushSeg = () => {
    if (seg.length === 0) return;
    const upper = seg.map((idx, k) => `${k ? "L" : "M"}${x(idx)},${y(rows[idx][2] as number)}`).join("");
    const lower = [...seg].reverse().map((idx) => `L${x(idx)},${y(rows[idx][1] as number)}`).join("");
    bandPaths.push(`${upper}${lower}Z`);
    seg = [];
  };
  rows.forEach((r, i) => {
    if (r[1] != null && r[2] != null) seg.push(i);
    else flushSeg();
  });
  flushSeg();
  const ticks = niceTicks(-ext, ext, 4);
  const onMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - r.left) * width) / r.width;
    const i = Math.round(((px - m.l) / iw) * (rows.length - 1));
    setHover(i >= 0 && i < rows.length ? i : null);
  };
  const inside = (r: (typeof rows)[number]) => r[1] != null && r[2] != null && r[3] != null && r[1] <= r[3] && r[3] <= r[2];
  const f = (v: number | null) => (v == null ? "–" : `${(v * 100).toFixed(2)}%`);
  const h = hover == null ? null : rows[hover];
  return (
    <div className="chart" ref={ref}>
      <div className="legend">
        <span><span className="key" style={{ background: "var(--band-edge)", height: 8 }} />80% range</span>
        <span><svg width="10" height="10"><circle cx="5" cy="5" r="3" fill="var(--ink-2)" /></svg> actual, inside</span>
        <span><svg width="12" height="12"><circle cx="6" cy="6" r="4" fill="none" stroke="var(--s2)" strokeWidth="2" /></svg> actual, outside</span>
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="80% forecast range against actual daily return"
        onPointerMove={onMove} onPointerLeave={() => setHover(null)}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={m.l} x2={m.l + iw} y1={y(t)} y2={y(t)} stroke={t === 0 ? "var(--axis)" : "var(--grid)"} />
            <text x={m.l - 6} y={y(t) + 4} textAnchor="end">{(t * 100).toFixed(0)}%</text>
          </g>
        ))}
        {dateTicks(rows.map((r) => r[0]), Math.max(2, Math.floor(iw / 90))).map((i) => (
          <text key={i} x={x(i)} y={height - 6} textAnchor="middle">{shortDate(rows[i][0], rows.length)}</text>
        ))}
        {bandPaths.map((d, i) => (
          <path key={i} d={d} fill="var(--band)" stroke="var(--band-edge)" strokeWidth={1} />
        ))}
        {rows.map((r, i) =>
          r[3] == null ? null : inside(r) ? (
            <circle key={i} cx={x(i)} cy={y(r[3])} r={2.5} fill="var(--ink-2)" />
          ) : (
            <circle key={i} cx={x(i)} cy={y(r[3])} r={4} fill="var(--surface)" stroke="var(--s2)" strokeWidth={2} />
          ),
        )}
        {hover != null && <line x1={x(hover)} x2={x(hover)} y1={m.t} y2={m.t + ih} stroke="var(--axis)" />}
      </svg>
      {h && (
        <Tooltip width={width} tip={{
          x: x(hover as number), y: m.t,
          content: (
            <>
              <div style={{ marginBottom: 4 }}>{h[0]}</div>
              <div className="row"><span>actual</span><strong>{f(h[3])}</strong></div>
              <div className="row"><span>range</span><strong>{f(h[1])} to {f(h[2])}</strong></div>
              <div className="row"><span>{inside(h) ? "✓ inside" : "✕ outside"}</span></div>
            </>
          ),
        }} />
      )}
    </div>
  );
}

// Ranked horizontal bars, one hue, value labels at the bar end.
export function RankedBars({ items, format, title }: { items: { label: string; value: number; flag?: boolean }[]; format: (v: number) => string; title: string }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const rowH = 30;
  const labelW = Math.min(170, width * 0.42);
  const max = items.length > 0 ? Math.max(...items.map((d) => d.value)) : 1;
  const min = items.length > 0 ? Math.min(0, ...items.map((d) => d.value)) : 0;
  const iw = width - labelW - 64;
  const sx = (v: number) => ((v - min) / (max - min || 1)) * iw;
  return (
    <div className="chart" ref={ref}>
      <svg viewBox={`0 0 ${width} ${items.length * rowH + 4}`} role="img" aria-label={title}>
        {items.map((d, i) => (
          <g key={d.label} onPointerEnter={() => setHover(i)} onPointerLeave={() => setHover(null)}>
            <rect x={0} y={i * rowH} width={width} height={rowH} fill={hover === i ? "var(--grid)" : "transparent"} />
            <text x={labelW - 8} y={i * rowH + 19} textAnchor="end" style={{ fill: "var(--ink)", fontSize: 12 }}>
              {d.label}{d.flag ? " ⚠" : ""}
            </text>
            <rect x={labelW + sx(Math.min(0, d.value))} y={i * rowH + 7} width={Math.max(2, Math.abs(sx(d.value) - sx(0)))}
              height={rowH - 14} rx={4} fill="var(--s1)" />
            <text x={labelW + sx(Math.max(0, d.value)) + 6} y={i * rowH + 19}>{format(d.value)}</text>
          </g>
        ))}
      </svg>
    </div>
  );
}
