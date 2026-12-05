import { useMemo, useState } from "react";
import { AlertTriangle, Check, CheckCheck, ExternalLink, ShieldAlert, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { compact, day, hh, num, pct, post, signedPct, sum } from "@/lib/api";
import type { MissionView } from "@/lib/mission";
import { cityTotals, unservedAtQ90NoAction, zoneRows, type Sim, type ZoneRow } from "@/lib/derive";
import { Bars, FanChart, Heatmap, Legend, RangeBar } from "./charts";
import ZoneMap from "./ZoneMap";

/* ------------------------------------------------------------------ shell */

export function Stage({ id, n, title, question, ready, waiting, children }: {
  id: string; n: string; title: string; question: string; ready: boolean; waiting: string; children?: React.ReactNode;
}) {
  return (
    <section id={id} className="scroll-mt-32">
      <header className="mb-4 flex items-end gap-4">
        <span className={cn("flex size-12 flex-none items-center justify-center text-[20px] font-black transition-colors",
          ready ? "bg-cab text-ink" : "bg-ink/10 text-ink/40")}>{n}</span>
        <div>
          <div className="dv-kicker text-muted-foreground">{title}</div>
          <h2 className="text-title">“{question}”</h2>
        </div>
      </header>
      {ready ? <div className="rise-in">{children}</div> : (
        <div className="flex h-28 items-center justify-center border border-dashed border-ink/20 font-mono text-[12px] text-muted-foreground">
          <span className="pulse-dot mr-2 size-2 bg-cab" />{waiting}
        </div>
      )}
    </section>
  );
}

function Panel({ className, children, title, aside }: { className?: string; children: React.ReactNode; title?: string; aside?: React.ReactNode }) {
  return (
    <div className={cn("relative border border-ink/10 bg-paper p-5", className)}>
      {(title || aside) && <div className="mb-4 flex items-center justify-between gap-3">
        {title && <h3 className="text-heading">{title}</h3>}{aside}
      </div>}
      {children}
    </div>
  );
}

function Kpi({ label, value, hint, accent, i = 0 }: { label: string; value: React.ReactNode; hint?: React.ReactNode; accent?: boolean; i?: number }) {
  return (
    <div className={cn("rise-in relative border p-4", accent ? "border-ink bg-cab" : "border-ink/10 bg-paper")} style={{ ["--i" as any]: i }}>
      <div className="dv-kicker text-ink/60">{label}</div>
      <div className="dv-number mt-1 text-[34px] leading-none">{value}</div>
      {hint && <div className="mt-2 text-label text-ink/65">{hint}</div>}
    </div>
  );
}

const RISK: Record<string, "positive" | "cab" | "negative"> = { low: "positive", medium: "cab", high: "negative" };

/* ------------------------------------------------------------------ 01 understand */

export function Understand({ v, focus, setFocus }: { v: MissionView; focus?: string; setFocus: (z: string) => void }) {
  const t = cityTotals(v)!;
  const city = v.data?.citywide;
  const rows = zoneRows(v, { trips_per_vehicle_h: 2.5, cost_per_reposition_usd: 0, assumptions: [] });
  const busiest = [...rows].sort((a, b) => b.total50 - a.total50).slice(0, 5);
  const vsWeek = t.naive ? t.q50 / t.naive - 1 : 0;
  const scope = v.spec?.scope === "borough" ? v.spec.borough : v.spec?.scope === "zones" ? v.spec.zone_names?.join(", ") : "all active zones";

  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi i={0} accent label={`Pickups next ${t.hours} h · Q50`} value={compact(t.q50)}
          hint={<>range {compact(t.q10)} – {compact(t.q90)} (Q10–Q90)</>} />
        <Kpi i={1} label="vs same day last week" value={<span className={vsWeek > 0 ? "text-ink" : ""}>{signedPct(vsWeek)}</span>}
          hint={<>{compact(t.naive)} pickups last week · {t.zones} zones, {scope}</>} />
        <Kpi i={2} label="Peak hour" value={hh(t.peakTs)} hint={<>{day(t.peakTs)} · {num(t.hourly50[t.peak])} pickups/h Q50</>} />
        <Kpi i={3} label="Citywide, last 24 h" value={compact(city?.last_24h)}
          hint={city ? <>tomorrow last week: {compact(city.same_day_last_week)} citywide</> : "–"} />
      </div>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_300px]">
        <div className="flex flex-col gap-4">
          <ZoneMap values={v.forecast!.zones.map((z) => ({ zone_id: z.zone_id, value: sum(z.q50), surge: sum(z.naive) ? sum(z.q50) / sum(z.naive) - 1 : null }))}
            onPick={setFocus} active={focus} focusManhattan={v.spec?.borough === "Manhattan" || v.spec?.scope === "borough"} className="h-[380px]" />
        </div>
        <div className="flex flex-col gap-4">
          <Panel title="Busiest zones">
            <ol className="flex flex-col gap-2">
              {busiest.map((r, i) => (
                <li key={r.zone.zone_id}>
                  <button onClick={() => setFocus(r.zone.zone_id)} className="grid w-full grid-cols-[20px_1fr_auto] items-baseline gap-2 text-left hover:underline">
                    <span className="font-mono text-[11px] text-muted-foreground">{i + 1}</span>
                    <span className="truncate text-label font-semibold">{r.zone.zone_name}</span>
                    <span className="dv-number text-label">{compact(r.total50)}</span>
                  </button>
                </li>
              ))}
            </ol>
          </Panel>
          <Panel title="Unusual patterns">
            {!v.evaluation ? <p className="font-mono text-[12px] text-muted-foreground">Evaluation Agent is checking…</p>
              : v.evaluation.warnings.length === 0 ? <p className="text-label text-muted-foreground">No anomaly detected on the last observed day.</p>
              : <ul className="flex flex-col gap-2">{v.evaluation.warnings.slice(0, 5).map((w: string) => (
                  <li key={w} className="flex gap-2 text-label"><AlertTriangle className="mt-0.5 size-3.5 flex-none text-[#b98700]" />{w}</li>))}</ul>}
          </Panel>
        </div>
      </div>
      <Panel title="Hour by hour · zone × hour (Q50)" aside={<span className="dv-kicker text-muted-foreground">click a zone</span>}>
        <Heatmap zones={v.forecast!.zones} onPick={setFocus} active={focus} />
      </Panel>
    </div>
  );
}

/* ------------------------------------------------------------------ 02 identify */

export function Identify({ v, sim, focus, setFocus }: { v: MissionView; sim: Sim; focus?: string; setFocus: (z: string) => void }) {
  const rows = zoneRows(v, sim);
  const max = Math.max(...rows.map((r) => r.q90)) * 1.05;
  const sel = rows.find((r) => r.zone.zone_id === focus) ?? rows[0];
  const atRisk = rows.filter((r) => r.gap90 > 0).length;
  return (
    <div className="flex flex-col gap-4">
      <Panel title={`${atRisk} of ${rows.length} zones short at Q90`}
        aside={<span className="dv-kicker text-muted-foreground">supply simulated = same hour last week</span>}>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[760px] text-label">
            <thead>
              <tr className="dv-kicker border-b border-ink/10 text-left text-[10px] text-muted-foreground">
                <th className="py-2 pr-3 font-medium">#</th><th className="pr-3 font-medium">Zone</th>
                <th className="pr-3 font-medium">Peak hour range · Q10–Q90</th>
                <th className="pr-3 text-right font-medium">Q50 / Q90</th>
                <th className="pr-3 text-right font-medium">vs last wk</th>
                <th className="pr-3 text-right font-medium">Gap Q50 → Q90</th>
                <th className="font-medium">Risk</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={r.zone.zone_id} onClick={() => setFocus(r.zone.zone_id)}
                  className={cn("cursor-pointer border-b border-ink/5 transition-colors hover:bg-cab/10", sel?.zone.zone_id === r.zone.zone_id && "bg-cab/15")}>
                  <td className="py-2.5 pr-3 font-mono text-[11px] text-muted-foreground">{i + 1}</td>
                  <td className="pr-3"><div className="font-semibold">{r.zone.zone_name}</div><div className="font-mono text-[11px] text-muted-foreground">peak {hh(r.zone.ts[r.peakIdx])}</div></td>
                  <td className="w-[220px] pr-3"><RangeBar q10={r.q10} q50={r.q50} q90={r.q90} supply={r.supply} max={max} /></td>
                  <td className="dv-number pr-3 text-right">{num(r.q50)} <span className="text-muted-foreground">/ {num(r.q90)}</span></td>
                  <td className={cn("dv-number pr-3 text-right", r.surge > 0.25 && "text-negative")}>{signedPct(r.surge)}</td>
                  <td className="pr-3 text-right">{r.gap90 > 0
                    ? <span className="dv-number">{r.veh50} → <span className="dv-hl">{r.veh90}</span> <span className="font-mono text-[11px] font-normal text-muted-foreground">veh</span></span>
                    : <span className="text-muted-foreground">covered</span>}</td>
                  <td><Badge variant={RISK[r.risk]}>{r.risk}</Badge>{r.reasons[0] && <div className="mt-0.5 max-w-[180px] truncate text-[11px] text-muted-foreground">{r.reasons[0]}</div>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="mt-3 flex flex-wrap gap-4 font-mono text-[11px] text-muted-foreground">
          <span className="flex items-center gap-1.5"><span className="h-2.5 w-4 bg-cab/40" />Q10–Q90</span>
          <span className="flex items-center gap-1.5"><span className="h-3 w-[3px] bg-ink" />Q50</span>
          <span className="flex items-center gap-1.5"><span className="h-3 border-l-2 border-dotted border-naive" />simulated supply</span>
          <span>gap = vehicles to add at {sim.trips_per_vehicle_h} pickups/vehicle-hour</span>
        </div>
      </Panel>
      {sel && <ZoneChart v={v} row={sel} />}
    </div>
  );
}

function ZoneChart({ v, row, actual }: { v: MissionView; row: ZoneRow; actual?: number[] }) {
  const z = row.zone;
  return (
    <Panel title={`${z.zone_name} · next ${z.ts.length} h`} aside={<Legend history actual={!!actual} />}>
      <FanChart key={z.zone_id + (actual ? "a" : "")} ts={z.ts} q10={z.q10} q50={z.q50} q90={z.q90} naive={z.naive} history={z.history} actual={actual} />
      <div className="mt-2 font-mono text-[11px] text-muted-foreground">{v.forecast?.model} · multivariate across {v.forecast?.zones.length} zones · spec_hash {v.forecast?.spec_hash}{v.forecast?.cached && " · cache hit"}</div>
    </Panel>
  );
}

/* ------------------------------------------------------------------ 03 recommend */

export function Recommend({ v, sim }: { v: MissionView; sim: Sim }) {
  const d = v.decision;
  const ev = v.evaluation;
  const noAction = unservedAtQ90NoAction(v);
  const plans = [d.q50_plan, d.q90_plan];
  const chosen = d.chosen === "q90" ? d.q90_plan : d.q50_plan;
  return (
    <div className="flex flex-col gap-4">
      <div className="relative border-2 border-ink bg-paper p-6 shadow-[8px_8px_0_0_var(--dv-accent)]">
        <span className="dv-cross -top-[10px] -left-[10px]" />
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <Badge variant="ink">Decision Agent · plan on {d.chosen.toUpperCase()}</Badge>
          {ev && <Badge variant={RISK[ev.risk_level]}>forecast risk {ev.risk_level}</Badge>}
          {v.gate && v.gate.route !== "proceed" && <Badge variant="cab"><ShieldAlert className="size-3" />escalated to human</Badge>}
          <Badge variant="neutral">approval required</Badge>
        </div>
        <p className="text-[24px] leading-[1.25] font-bold tracking-[-0.025em] sm:text-[28px]">{d.operator_message}</p>
        <p className="mt-3 max-w-3xl text-body text-ink/70">{d.rationale}</p>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        {plans.map((p: any) => {
          const on = p.basis === d.chosen;
          const avoided = Math.max(0, noAction - p.expected_unserved_if_q90_hits);
          return (
            <div key={p.basis} className={cn("relative border p-5", on ? "border-2 border-ink bg-cab" : "border-ink/10 bg-paper")}>
              <div className="flex items-center justify-between">
                <span className="dv-kicker">Act on {p.basis.toUpperCase()} {p.basis === "q90" ? "· bad but plausible" : "· median"}</span>
                {on && <Badge variant="ink"><Check className="size-3" />chosen</Badge>}
              </div>
              <div className="mt-3 grid grid-cols-3 gap-3">
                <Metric label="Vehicles" value={num(p.vehicles)} />
                <Metric label="Repositioning" value={`$${compact(p.repositioning_cost_usd)}`} />
                <Metric label="Unserved if Q90" value={compact(p.expected_unserved_if_q90_hits)} />
              </div>
              <div className="mt-3 border-t border-ink/15 pt-3 text-label">
                avoids <b className="dv-number">{compact(avoided)}</b> unserved pickups vs doing nothing
                {avoided > 0 && <> · <b className="dv-number">${(p.repositioning_cost_usd / avoided).toFixed(2)}</b> per trip saved</>}
              </div>
            </div>
          );
        })}
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <Panel title="Where the vehicles go">
          <Bars rows={chosen.actions.slice(0, 8).map((a: any, i: number) => ({ label: a.zone_name, value: a.vehicles, tone: i === 0 ? "cab" : "ink" }))}
            format={(x) => `${num(x)}`} />
        </Panel>
        <Panel title="Uncertainty & assumptions">
          <ul className="flex flex-col gap-2 text-label">
            {ev?.narrative && <li className="text-ink">{ev.narrative}</li>}
            {(d.assumptions ?? sim.assumptions).map((a: string) => <li key={a} className="text-muted-foreground">· {a}</li>)}
          </ul>
        </Panel>
      </div>
    </div>
  );
}

function Metric({ label, value }: { label: string; value: React.ReactNode }) {
  return <div><div className="font-mono text-[10px] tracking-[0.06em] text-ink/60 uppercase">{label}</div><div className="dv-number text-[26px] leading-tight">{value}</div></div>;
}

/* ------------------------------------------------------------------ 04 approve */

export function Approve({ v, sim, setView }: { v: MissionView; sim: Sim; setView: (f: (x: MissionView) => MissionView) => void }) {
  const actions = v.actions ?? [];
  const [log, setLog] = useState<string[]>([]);
  const [pending, setPending] = useState<string | null>(null);

  async function decide(ids: string[], approve: boolean) {
    for (const id of ids) {
      setPending(id);
      try {
        const r = await post(`/api/approvals/${id}`, { approve, operator: "fleet-operator" });
        setView((x) => ({ ...x, actions: x.actions?.map((a) => (a.action_id === id ? { ...a, status: r.status } : a)) }));
        setLog((l) => [`${new Date().toISOString().slice(11, 19)}  ${r.sandbox_execution}`, ...l]);
      } catch (e: any) {
        setLog((l) => [`error: ${e.message}`, ...l]);
      }
    }
    setPending(null);
  }

  const open = actions.filter((a) => a.status === "pending_approval");
  const approved = actions.filter((a) => a.status === "approved");
  const veh = sum(approved.map((a) => a.vehicles));
  const plan = v.decision.chosen === "q90" ? v.decision.q90_plan : v.decision.q50_plan;
  const avoidedPerVehicle = plan.vehicles ? Math.max(0, unservedAtQ90NoAction(v) - plan.expected_unserved_if_q90_hits) / plan.vehicles : 0;

  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
      <Panel title="Proposed actions" aside={open.length > 1 && (
        <Button size="sm" variant="approve" onClick={() => decide(open.map((a) => a.action_id), true)} disabled={!!pending}>
          <CheckCheck />Approve all {open.length}</Button>)}>
        <ul className="flex flex-col divide-y divide-ink/10">
          {actions.map((a) => (
            <li key={a.action_id} className="flex flex-wrap items-center gap-3 py-3">
              <span className="dv-number flex size-12 flex-none items-center justify-center bg-ink text-[18px] text-white">{a.vehicles}</span>
              <div className="min-w-0 flex-1">
                <div className="font-semibold">{a.zone_name}</div>
                <div className="font-mono text-[11px] text-muted-foreground">{hh(String(a.window_start))} → {hh(String(a.window_end))} · peak Q50 {num(a.q50)} / Q90 {num(a.q90)} · {String(a.basis).toUpperCase()}</div>
              </div>
              {a.status === "pending_approval" ? (
                <div className="flex gap-2">
                  <Button size="sm" variant="approve" onClick={() => decide([a.action_id], true)} disabled={!!pending}><Check />Approve</Button>
                  <Button size="sm" variant="reject" onClick={() => decide([a.action_id], false)} disabled={!!pending}><X />Reject</Button>
                </div>
              ) : <Badge variant={a.status === "approved" ? "positive" : "negative"}>{a.status}</Badge>}
            </li>
          ))}
        </ul>
      </Panel>
      <div className="flex flex-col gap-4">
        <div className="grid grid-cols-2 gap-3">
          <Kpi accent={veh > 0} label="Vehicles approved" value={num(veh)} hint={`of ${num(plan.vehicles)} proposed`} />
          <Kpi label="Est. trips protected" value={compact(veh * avoidedPerVehicle)} hint={`$${compact(veh * sim.cost_per_reposition_usd)} repositioning`} />
        </div>
        <div className="dv-panel p-4">
          <div className="dv-kicker mb-2 text-panel-muted">Simulated execution · sandbox</div>
          <div className="flex max-h-52 min-h-24 flex-col gap-1 overflow-auto font-mono text-[12px] text-[#d6d6d6]">
            {log.length === 0 ? <span className="text-panel-muted">Nothing dispatched. Each approval is logged in ClickHouse and scored in Langfuse.</span>
              : log.map((l, i) => <span key={i} className={cn("rise-in", l.includes("would dispatch") ? "text-cab" : "")}>{l}</span>)}
          </div>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ 05 measure */

export function Measure({ v, backtest, focus, setFocus, sim }: { v: MissionView; backtest: any; focus?: string; setFocus: (z: string) => void; sim: Sim }) {
  const o = v.outcome;
  const rows = useMemo(() => zoneRows(v, sim), [v, sim]);
  const sel = rows.find((r) => r.zone.zone_id === focus) ?? rows[0];
  const p = backtest?.pooled;
  return (
    <div className="flex flex-col gap-4">
      {o?.available ? (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Kpi accent label="Timestral WAPE" value={pct(o.wape, 1)} hint={<>seasonal naive {pct(o.naive_wape, 1)}</>} />
            <Kpi label="Q90 coverage" value={pct(o.q90_coverage)} hint="share of hours ≤ Q90 · target 90%" />
            <Kpi label="Actual vs Q50" value={compact(o.actual_pickups)} hint={<>forecast {compact(o.q50_pickups)} · {signedPct(o.actual_pickups / o.q50_pickups - 1)}</>} />
            <Kpi label="Trips recovered (sim.)" value={compact(o.decision_impact?.trips_recovered)} hint="unserved without action − with plan" />
          </div>
          {o.q90_coverage < 0.75 && (
            <div className="flex gap-3 border-2 border-negative bg-negative-soft p-4 text-label">
              <AlertTriangle className="size-4 flex-none text-negative" />
              <span><b>Miss, reported honestly.</b> Actual demand broke above the forecast range ({pct(o.q90_coverage)} of hours under Q90). This is the case the Evaluation Agent and the human approval gate exist for.</span>
            </div>
          )}
          <div className="grid gap-4 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
            {sel && <div className="flex flex-col gap-2">
              <ZoneChart v={v} row={sel} actual={o.actual_by_zone?.[sel.zone.zone_id]} />
              <div className="flex flex-wrap gap-1.5">{rows.slice(0, 8).map((r) => (
                <button key={r.zone.zone_id} onClick={() => setFocus(r.zone.zone_id)}
                  className={cn("border px-2 py-1 text-[12px]", r.zone.zone_id === sel.zone.zone_id ? "border-ink bg-ink text-white" : "border-ink/15 bg-paper hover:border-ink/50")}>{r.zone.zone_name}</button>))}</div>
            </div>}
            {o.decision_impact && <Panel title="Did the recommendation help?">
              <Bars rows={[
                { label: "No action", value: o.decision_impact.unserved_no_action, tone: "muted" },
                { label: `Plan ${o.decision_impact.chosen === "q90" ? "Q50" : "Q90"} (not chosen)`, value: o.decision_impact.unserved_other_plan, tone: "naive" },
                { label: `Plan ${o.decision_impact.chosen.toUpperCase()} (chosen)`, value: o.decision_impact.unserved_chosen_plan, tone: "cab" },
              ]} format={(x) => compact(x)} />
              <p className="mt-3 font-mono text-[11px] text-muted-foreground">Unserved pickups over the horizon, replaying actual demand against simulated supply. Computed after the decision was stored; never shown to an agent.</p>
            </Panel>}
          </div>
        </>
      ) : (
        <Panel><p className="text-label text-muted-foreground">{o?.reason ?? "Actuals for this horizon are not in the dataset."}</p></Panel>
      )}

      {v.evaluation && <Panel title="Evaluation Agent report · before the decision" aside={<Badge variant={RISK[v.evaluation.risk_level]}>risk {v.evaluation.risk_level}</Badge>}>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[620px] text-label">
            <thead><tr className="dv-kicker border-b border-ink/10 text-left text-[10px] text-muted-foreground">
              <th className="py-2 font-medium">Zone</th><th className="text-right font-medium">Q10–Q90 width / Q50</th>
              <th className="text-right font-medium">Anomaly (last 24 h)</th><th className="text-right font-medium">Past WAPE</th>
              <th className="text-right font-medium">Past Q90 coverage</th></tr></thead>
            <tbody>{v.evaluation.zones.map((z: any) => (
              <tr key={z.zone_id} className="border-b border-ink/5">
                <td className="py-2 font-semibold">{z.zone_name}</td>
                <td className="dv-number text-right">{pct(z.interval_ratio)}</td>
                <td className={cn("dv-number text-right", z.anomaly_score >= 0.3 && "text-negative")}>{pct(z.anomaly_score)}</td>
                <td className="dv-number text-right">{pct(z.past_wape, 1)}</td>
                <td className={cn("dv-number text-right", z.past_q90_coverage != null && z.past_q90_coverage < 0.8 && "text-negative")}>{pct(z.past_q90_coverage)}</td>
              </tr>))}</tbody>
          </table>
        </div>
        <p className="mt-3 font-mono text-[11px] text-muted-foreground">Anomaly = share of the last observed day outside Timestral's own Q10–Q90. Past accuracy uses backtest hours strictly before as_of.</p>
      </Panel>}

      {p && <Panel title="Model performance · rolling backtest" aside={<span className="dv-kicker text-muted-foreground">{p.model} vs {p.baseline}</span>}>
        <div className="grid gap-6 lg:grid-cols-[260px_minmax(0,1fr)]">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-1">
            <Metric label="Skill vs naive (WAPE)" value={signedPct(p.skill_wape, 1)} />
            <Metric label="Q90 coverage" value={pct(p.q90_coverage, 1)} />
            <Metric label="Points scored" value={num(p.points)} />
          </div>
          <DayBars rows={backtest.by_day} />
        </div>
        {v.trace_url && <a href={v.trace_url} target="_blank" rel="noreferrer" className="mt-4 inline-flex items-center gap-1.5 text-label font-semibold underline decoration-cab decoration-2 underline-offset-4">Open this run in Langfuse (latency, tokens, cost, scores) <ExternalLink className="size-3.5" /></a>}
      </Panel>}
    </div>
  );
}

function DayBars({ rows }: { rows: any[] }) {
  const max = Math.max(...rows.flatMap((r) => [r.wape, r.naive_wape])) * 1.05;
  return (
    <div>
      <div className="flex h-40 items-end gap-1.5">
        {rows.map((r, i) => (
          <div key={r.day} className="group relative flex h-full flex-1 flex-col justify-end" title={`${r.day} · Timestral ${pct(r.wape, 1)} · naive ${pct(r.naive_wape, 1)} · Q90 cov ${pct(r.q90_coverage)}`}>
            <div className="flex h-full items-end gap-[2px]">
              <div className={cn("wipe-in flex-1", r.wape > r.naive_wape ? "bg-negative" : "bg-cab")} style={{ height: `${(r.wape / max) * 100}%`, animationDelay: `${i * 40}ms` }} />
              <div className="flex-1 bg-naive/50" style={{ height: `${(r.naive_wape / max) * 100}%` }} />
            </div>
            <div className="mt-1 text-center font-mono text-[10px] text-muted-foreground">{r.dow?.slice(0, 2)}<br />{String(r.day).slice(8, 10)}</div>
          </div>
        ))}
      </div>
      <div className="mt-2 flex gap-4 font-mono text-[11px] text-muted-foreground">
        <span className="flex items-center gap-1.5"><span className="size-2.5 bg-cab" />Timestral WAPE</span>
        <span className="flex items-center gap-1.5"><span className="size-2.5 bg-naive/50" />Seasonal naive</span>
        <span className="flex items-center gap-1.5"><span className="size-2.5 bg-negative" />day lost to naive</span>
      </div>
    </div>
  );
}
