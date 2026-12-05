import { useId, useRef, useState } from "react";
import { cn } from "@/lib/utils";
import { hh, num } from "@/lib/api";

/** History, Q10–Q90 fan, Q50, same-hour-last-week and (post-hoc) actuals: the video's "Next 24 h" shot. */
export function FanChart({
  ts, q10, q50, q90, naive, history: fullHistory = [], actual, height = 280, className,
}: {
  ts: string[]; q10: number[]; q50: number[]; q90: number[]; naive?: number[];
  history?: number[]; actual?: number[]; height?: number; className?: string;
}) {
  const clip = useId().replace(/:/g, "");
  const svgRef = useRef<SVGSVGElement>(null);
  const [hover, setHover] = useState<number | null>(null);   // index into ts (forecast hours)
  const history = fullHistory.slice(-24);   // one day of context keeps the forecast readable
  const W = 1200, H = height, P = { l: 40, r: 44, t: 18, b: 30 };
  const n = history.length + ts.length;
  const max = Math.max(10, ...history, ...q90, ...(naive || []), ...(actual || [])) * 1.08;
  const x = (i: number) => P.l + (i / Math.max(n - 1, 1)) * (W - P.l - P.r);
  const y = (v: number) => H - P.b - (v / max) * (H - P.t - P.b);
  const off = history.length;
  const path = (vals: number[], start: number) =>
    vals.map((v, i) => `${i ? "L" : "M"}${x(start + i).toFixed(1)},${y(v).toFixed(1)}`).join("");
  const band = path(q90, off) + q10.map((_, i) => {
    const j = q10.length - 1 - i;
    return `L${x(off + j).toFixed(1)},${y(q10[j]).toFixed(1)}`;
  }).join("") + "Z";
  const ticks = [0, 0.5, 1].map((f) => Math.round((max / 1.08) * f));
  const last = ts.length - 1;

  const onMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const r = svgRef.current!.getBoundingClientRect();
    const vx = ((e.clientX - r.left) / r.width) * W;
    const i = Math.round(((vx - P.l) / (W - P.l - P.r)) * Math.max(n - 1, 1)) - off;
    setHover(i >= 0 && i < ts.length ? i : null);
  };
  const hx = hover != null ? x(off + hover) : 0;

  return (
    <div className="relative">
    <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} className={cn("h-auto w-full touch-none", className)} role="img"
      aria-label="Demand forecast with Q10 to Q90 range" onPointerMove={onMove} onPointerLeave={() => setHover(null)}>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={P.l} x2={W - P.r} y1={y(t)} y2={y(t)} stroke="var(--dv-line)" />
          <text x={P.l - 8} y={y(t) + 4} className="fill-muted-foreground font-mono text-[11px]" textAnchor="end">{t}</text>
        </g>
      ))}
      {history.length > 0 && (
        <>
          <path d={path(history, 0)} fill="none" stroke="var(--dv-ink)" strokeWidth="2" opacity=".55" />
          <line x1={x(off)} x2={x(off)} y1={P.t - 6} y2={H - P.b} stroke="var(--dv-ink)" strokeDasharray="5 5" opacity=".5" />
          <text x={x(off) + 6} y={P.t + 4} className="fill-muted-foreground font-mono text-[11px]">now</text>
        </>
      )}
      <clipPath id={clip}><rect x={x(off)} y="0" height={H} width={W} className="wipe-in" /></clipPath>
      <g clipPath={`url(#${clip})`} className="wipe-in">
        <path d={band} fill="var(--dv-accent)" opacity=".28" />
        <path d={path(q90, off)} fill="none" stroke="var(--dv-accent)" strokeWidth="1.5" strokeDasharray="5 4" />
        {naive && <path d={path(naive, off)} fill="none" stroke="var(--dv-blue)" strokeWidth="1.6" strokeDasharray="2 4" />}
        <path d={path(q50, off)} fill="none" stroke="var(--dv-accent)" strokeWidth="3.2" />
        {actual && <path d={path(actual, off)} fill="none" stroke="var(--dv-ink)" strokeWidth="2.4" />}
      </g>
      <text x={x(off + last) + 6} y={y(q90[last]) + 4} className="fill-[#b98700] font-mono text-[11px] font-semibold">Q90</text>
      <text x={x(off + last) + 6} y={y(q50[last]) + 4} className="fill-ink font-mono text-[11px] font-semibold">Q50</text>
      {ts.map((t, i) => (i % 6 === 0 ? (
        <text key={t} x={x(off + i)} y={H - 9} className="fill-muted-foreground font-mono text-[11px]" textAnchor="middle">{hh(t)}</text>
      ) : null))}
      {hover != null && (
        <g pointerEvents="none">
          <line x1={hx} x2={hx} y1={P.t} y2={H - P.b} stroke="var(--dv-ink)" strokeWidth="1" />
          <circle cx={hx} cy={y(q50[hover])} r="4.5" fill="var(--dv-accent)" stroke="var(--dv-ink)" strokeWidth="1.5" />
          {actual && <circle cx={hx} cy={y(actual[hover])} r="3.5" fill="var(--dv-ink)" />}
        </g>
      )}
    </svg>
    {hover != null && (
      <div className="pointer-events-none absolute top-2 z-10 min-w-[170px] border border-ink bg-paper px-3 py-2 shadow-[3px_3px_0_0_var(--dv-ink)]"
        style={hx / W > 0.6 ? { right: `${100 - (hx / W) * 100 + 1.5}%` } : { left: `${(hx / W) * 100 + 1.5}%` }}>
        <div className="font-mono text-[10px] tracking-[0.06em] text-muted-foreground uppercase">{hh(ts[hover])} · pickups / hour</div>
        <div className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-[12px]">
          <span className="text-muted-foreground">Likely (Q50)</span><b className="dv-number text-right">{num(q50[hover])}</b>
          <span className="text-muted-foreground">Range Q10–Q90</span><span className="dv-number text-right">{num(q10[hover])}–{num(q90[hover])}</span>
          {naive && <><span className="text-muted-foreground">Last week</span><span className="dv-number text-right">{num(naive[hover])}</span></>}
          {actual && <><span className="text-muted-foreground">Actual</span><b className="dv-number text-right">{num(actual[hover])}</b></>}
        </div>
      </div>
    )}
    </div>
  );
}

export function Legend({ actual, history }: { actual?: boolean; history?: boolean }) {
  const item = (swatch: React.ReactNode, label: string) => (
    <span className="flex items-center gap-1.5">{swatch}<span>{label}</span></span>
  );
  return (
    <div className="dv-kicker flex flex-wrap gap-x-4 gap-y-1 text-muted-foreground">
      {item(<span className="h-[3px] w-4 bg-cab" />, "Q50")}
      {item(<span className="h-2.5 w-4 bg-cab/30" />, "Q10–Q90")}
      {item(<span className="h-0 w-4 border-t-2 border-dotted border-naive" />, "Same hour last week")}
      {history && item(<span className="h-[2px] w-4 bg-ink/50" />, "History")}
      {actual && item(<span className="h-[2px] w-4 bg-ink" />, "Actual (post-hoc)")}
    </div>
  );
}

/** Zones × hours, pixel blocks like the video's intro cluster. Intensity = Q50 / max; dot = surge vs last week. */
export function Heatmap({ zones, onPick, active }: {
  zones: { zone_id: string; zone_name: string; ts: string[]; q50: number[]; naive: number[] }[];
  onPick?: (zone_id: string) => void; active?: string;
}) {
  const max = Math.max(1, ...zones.flatMap((z) => z.q50));
  const tone = (v: number) => {
    const f = v / max;
    if (f > 0.8) return "bg-ink";
    if (f > 0.6) return "dv-hatch bg-ink/80";
    if (f > 0.4) return "bg-cab";
    if (f > 0.25) return "bg-cab/55";
    if (f > 0.12) return "bg-cab/25";
    return "bg-ink/[0.04]";
  };
  const hours = zones[0]?.ts ?? [];
  return (
    <div className="overflow-x-auto">
      <div className="min-w-[640px]">
        <div className="grid items-center gap-[3px]" style={{ gridTemplateColumns: `180px repeat(${hours.length}, minmax(0,1fr))` }}>
          <div />
          {hours.map((t, i) => (
            <div key={t} className="text-center font-mono text-[10px] text-muted-foreground">{i % 3 === 0 ? hh(t).slice(0, 2) : ""}</div>
          ))}
          {zones.map((z, r) => (
            <Row key={z.zone_id} z={z} r={r} tone={tone} onPick={onPick} active={active === z.zone_id} />
          ))}
        </div>
        <div className="mt-3 flex items-center gap-2 font-mono text-[11px] text-muted-foreground">
          <span>low</span>
          {["bg-ink/[0.04]", "bg-cab/25", "bg-cab/55", "bg-cab", "dv-hatch bg-ink/80", "bg-ink"].map((c) => (
            <span key={c} className={cn("size-3.5", c)} />
          ))}
          <span>peak · {num(max)} pickups/h</span>
          <span className="ml-3 flex items-center gap-1"><span className="size-1.5 rounded-full bg-negative" /> +25% vs same hour last week</span>
        </div>
      </div>
    </div>
  );
}

function Row({ z, r, tone, onPick, active }: any) {
  return (
    <>
      <button onClick={() => onPick?.(z.zone_id)}
        className={cn("truncate pr-2 text-left text-label font-medium hover:underline", active && "dv-hl")}>{z.zone_name}</button>
      {z.q50.map((v: number, i: number) => {
        const surge = z.naive[i] > 5 && v > z.naive[i] * 1.25;
        return (
          <button key={i} onClick={() => onPick?.(z.zone_id)}
            title={`${z.zone_name} · ${hh(z.ts[i])} · Q50 ${num(v)} · last week ${num(z.naive[i])}`}
            className={cn("pop-in relative aspect-square w-full", tone(v))} style={{ ["--i" as any]: r * 2 + i }}>
            {surge && <span className="absolute top-0.5 right-0.5 size-1.5 rounded-full bg-negative" />}
          </button>
        );
      })}
    </>
  );
}

/** One zone's Q10–Q90 peak range against the shared scale, Q50 tick and simulated supply marker. */
export function RangeBar({ q10, q50, q90, supply, max }: { q10: number; q50: number; q90: number; supply: number; max: number }) {
  const p = (v: number) => `${Math.min(100, (v / max) * 100)}%`;
  return (
    <div className="relative h-5 w-full min-w-[120px]">
      <div className="absolute inset-x-0 top-1/2 h-px bg-ink/10" />
      <div className="absolute top-1 h-3 bg-cab/40" style={{ left: p(q10), width: `calc(${p(q90)} - ${p(q10)})` }} />
      <div className="absolute top-0 h-5 w-[3px] bg-ink" style={{ left: p(q50) }} />
      <div className="absolute top-0 h-5 w-0 border-l-2 border-dotted border-naive" style={{ left: p(supply) }} title="simulated supply" />
    </div>
  );
}

/** Horizontal comparison bars (unserved trips, WAPE…). */
export function Bars({ rows, format = (v: number) => num(v) }: {
  rows: { label: string; value: number; tone?: "ink" | "cab" | "muted" | "naive"; note?: string }[];
  format?: (v: number) => string;
}) {
  const max = Math.max(1e-9, ...rows.map((r) => r.value));
  const tones = { ink: "bg-ink", cab: "bg-cab", muted: "bg-ink/15", naive: "bg-naive/70" };
  return (
    <div className="flex flex-col gap-2.5">
      {rows.map((r, i) => (
        <div key={r.label} className="grid grid-cols-[150px_1fr_auto] items-center gap-3">
          <span className="text-label">{r.label}</span>
          <div className="h-6 bg-ink/[0.04]">
            <div className={cn("wipe-in h-full", tones[r.tone || "ink"])} style={{ width: `${(r.value / max) * 100}%`, animationDelay: `${i * 120}ms` }} />
          </div>
          <span className="dv-number w-24 text-right">{format(r.value)}{r.note && <span className="ml-1 font-mono text-[11px] font-normal text-muted-foreground">{r.note}</span>}</span>
        </div>
      ))}
    </div>
  );
}
