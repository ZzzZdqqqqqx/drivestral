import { useMemo, useState } from "react";
import { AlertTriangle, Check, ChevronRight, ExternalLink } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { cn } from "@/lib/utils";
import { compact, day, hh, num, pct, post, signedPct, sum } from "@/lib/api";
import type { MissionView } from "@/lib/mission";
import { cityTotals, unservedAtQ90NoAction, zoneRows, type Sim } from "@/lib/derive";
import { Bars, FanChart, Heatmap, Legend, RangeBar } from "./charts";
import ZoneMap from "./ZoneMap";

/* ------------------------------------------------------------------ shared */

export function Section({ id, n, title, lead, ready, waiting, children }: {
  id: string; n: string; title: string; lead: string; ready: boolean; waiting: string; children?: React.ReactNode;
}) {
  return (
    <section id={id} className="scroll-mt-32">
      <header className="mb-3 flex items-baseline gap-2.5">
        <span className={cn("flex size-6 flex-none translate-y-0.5 items-center justify-center text-[12px] font-black transition-colors duration-200",
          ready ? "bg-cab text-ink" : "bg-ink/10 text-ink/40")}>{n}</span>
        <h2 className="text-[20px] font-bold tracking-[-0.03em]">{title}</h2>
        <p className="truncate text-body-sm text-muted-foreground">{lead}</p>
      </header>
      {ready ? <div className="rise-in">{children}</div> : (
        <div className="flex h-20 items-center gap-2 border border-dashed border-ink/20 px-4 font-mono text-[12px] text-muted-foreground">
          <span className="pulse-dot size-2 bg-cab" />{waiting}
        </div>
      )}
    </section>
  );
}

/** Secondary content, folded by default. */
export function More({ title, children, defaultOpen = false }: { title: string; children: React.ReactNode; defaultOpen?: boolean }) {
  return (
    <Collapsible defaultOpen={defaultOpen} className="border-t border-ink/10">
      <CollapsibleTrigger className="group flex w-full items-center gap-1.5 py-2.5 text-left text-label font-semibold text-ink/70 transition-colors duration-150 hover:text-ink">
        <ChevronRight className="size-3.5 transition-transform duration-200 ease-[var(--ease-out)] group-data-[state=open]:rotate-90" />
        {title}
      </CollapsibleTrigger>
      <CollapsibleContent><div className="pb-4">{children}</div></CollapsibleContent>
    </Collapsible>
  );
}

const RISK: Record<string, "positive" | "cab" | "negative"> = { low: "positive", medium: "cab", high: "negative" };

/* ------------------------------------------------------------------ 1. forecast */

export function Forecast({ v, sim, focus, setFocus }: { v: MissionView; sim: Sim; focus?: string; setFocus: (z: string) => void }) {
  const t = cityTotals(v)!;
  const rows = zoneRows(v, sim);
  const byDemand = [...rows].sort((a, b) => b.q90 - a.q90);
  const max = Math.max(...rows.map((r) => r.q90)) * 1.05;
  const sel = rows.find((r) => r.zone.zone_id === focus) ?? byDemand[0];
  const vsWeek = t.naive ? t.q50 / t.naive - 1 : 0;

  return (
    <div className="flex flex-col gap-3">
      <p className="max-w-4xl text-[16px] leading-snug">
        <b className="dv-number">{num(t.q50)}</b> pickups expected over the next {t.hours} h in {t.zones} zones
        {" "}(<b>{signedPct(vsWeek)}</b> vs the same day last week), peaking at <b>{hh(t.peakTs)}</b> on {day(t.peakTs)}.
      </p>

      <div className="grid gap-3 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
        <ZoneMap values={rows.map((r) => ({ zone_id: r.zone.zone_id, value: r.total50, surge: r.surge }))}
          onPick={setFocus} active={sel?.zone.zone_id} className="h-[clamp(280px,calc(100dvh-420px),520px)]"
          focusManhattan={v.spec?.scope === "borough" && v.spec?.borough === "Manhattan"} />
        <div className="border border-ink/10 bg-paper">
          <div className="grid grid-cols-[minmax(0,1fr)_96px_64px] gap-3 border-b border-ink/10 px-3 py-2 font-mono text-[10px] tracking-[0.06em] text-muted-foreground uppercase">
            <span>Busiest hour per zone</span><span>Range</span><span className="text-right">vs last wk</span>
          </div>
          <ul className="max-h-[clamp(244px,calc(100dvh-456px),484px)] overflow-y-auto">
            {byDemand.map((r) => (
              <li key={r.zone.zone_id}>
                <button onClick={() => setFocus(r.zone.zone_id)}
                  className={cn("grid w-full grid-cols-[minmax(0,1fr)_96px_64px] items-center gap-3 border-b border-ink/5 px-3 py-2 text-left transition-colors duration-150 hover:bg-cab/10",
                    sel?.zone.zone_id === r.zone.zone_id && "bg-cab/15")}>
                  <span className="min-w-0">
                    <span className="block truncate text-label font-semibold">{r.zone.zone_name}</span>
                    <span className="font-mono text-[11px] text-muted-foreground">{hh(r.zone.ts[r.peakIdx])} · {num(r.q50)}/h, up to {num(r.q90)}</span>
                  </span>
                  <RangeBar q10={r.q10} q50={r.q50} q90={r.q90} supply={r.supply} max={max} />
                  <span className={cn("dv-number text-right text-label", r.surge > 0.15 && "text-negative")}>{signedPct(r.surge)}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      </div>

      <div>
        <More defaultOpen title={`Hour by hour · ${sel?.zone.zone_name ?? ""} · hover the chart for values`}>
          {sel && <>
            <div className="mb-2"><Legend history /></div>
            <FanChart key={sel.zone.zone_id} ts={sel.zone.ts} q10={sel.zone.q10} q50={sel.zone.q50} q90={sel.zone.q90} naive={sel.zone.naive} history={sel.zone.history} />
            <p className="mt-1 font-mono text-[11px] text-muted-foreground">Q50 = median forecast · Q10–Q90 = 80% of plausible outcomes · {v.forecast?.model}, all zones forecast jointly</p>
          </>}
        </More>
        <More title="All zones × all hours (heatmap)">
          <Heatmap zones={v.forecast!.zones} onPick={setFocus} active={sel?.zone.zone_id} />
        </More>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ 2. decision */

export function Decision({ v, sim, setView }: { v: MissionView; sim: Sim; setView: (f: (x: MissionView) => MissionView) => void }) {
  const d = v.decision;
  const chosen = d.chosen === "q90" ? d.q90_plan : d.q50_plan;
  const other = d.chosen === "q90" ? d.q50_plan : d.q90_plan;
  const noAction = unservedAtQ90NoAction(v);
  const actions = (v.actions ?? []).slice().sort((a, b) => String(a.window_start).localeCompare(String(b.window_start)) || b.vehicles - a.vehicles);
  const pending = actions.filter((a) => a.status === "pending_approval");
  const [picked, setPicked] = useState<Set<string>>(() => new Set(pending.map((a) => a.action_id)));
  const [busy, setBusy] = useState(false);
  const [log, setLog] = useState<string[]>([]);
  const decided = actions.length > 0 && pending.length === 0;
  const approved = actions.filter((a) => a.status === "approved");
  const sel = pending.filter((a) => picked.has(a.action_id));
  const first = actions[0];

  async function submit(approveIds: string[], rejectIds: string[]) {
    setBusy(true);
    const calls = [...approveIds.map((id) => [id, true] as const), ...rejectIds.map((id) => [id, false] as const)];
    const results = await Promise.all(calls.map(([id, approve]) =>
      post(`/api/approvals/${id}`, { approve, operator: "fleet-operator" }).then((r) => [id, r] as const).catch(() => null)));
    const done = new Map(results.filter(Boolean).map((x) => [x![0], x![1]]));
    setView((x) => ({ ...x, actions: x.actions?.map((a) => (done.has(a.action_id) ? { ...a, status: done.get(a.action_id).status } : a)) }));
    setLog([...done.values()].filter((r) => r.status === "approved").map((r) => r.sandbox_execution));
    setBusy(false);
  }

  const gapOf = (zoneId: string) => {   // largest shortfall vs simulated supply, pickups/h, at the plan's sizing case
    const z = v.forecast?.zones.find((x) => x.zone_id === zoneId);
    if (!z) return null;
    const target = d.chosen === "q90" ? z.q90 : z.q50;
    return Math.max(0, ...target.map((q, i) => q - z.naive[i]));
  };
  const skipped = pending.filter((a) => !picked.has(a.action_id));

  const toggle = (id: string) => setPicked((p) => { const n = new Set(p); n.has(id) ? n.delete(id) : n.add(id); return n; });

  return (
    <div className="flex flex-col gap-4">
      <div className="border-2 border-ink bg-paper">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 bg-ink px-4 py-2 text-white">
          <span className="dv-kicker text-[10px]">You are approving</span>
          <span className="ml-auto font-mono text-[10px] text-cab uppercase">sandbox · no driver is dispatched</span>
        </div>
        <div className="p-4">
          <p className="text-[22px] leading-tight font-bold tracking-[-0.03em]">
            Move <span className="dv-hl">{num(chosen.vehicles)} idle vehicles</span> into {chosen.actions.length} zone{chosen.actions.length > 1 ? "s" : ""}
            {first && <>, first move by <span className="dv-hl">{day(String(first.window_start))} {hh(String(first.window_start))}</span></>}.
          </p>
          <div className="mt-3 grid gap-3 sm:grid-cols-3">
            <Fact label="Cost (simulated)" value={`$${compact(chosen.repositioning_cost_usd)}`} hint={`${num(chosen.vehicles)} moves × $${sim.cost_per_reposition_usd}`} />
            <Fact label="Trips saved if demand is high" value={compact(Math.max(0, noAction - chosen.expected_unserved_if_q90_hits))}
              hint={`unserved: ${compact(noAction)} with no move → ${compact(chosen.expected_unserved_if_q90_hits)}`} />
            <Fact label="Sized on" value={d.chosen === "q90" ? "High case · Q90" : "Median · Q50"}
              hint={d.chosen === "q90" ? "ready for a bad-but-plausible day" : "ready for a typical day"} />
          </div>
          <p className="mt-3 text-label text-muted-foreground">
            Alternative: sizing on {other.basis === "q90" ? "the high case (Q90)" : "the median (Q50)"} moves {num(other.vehicles)} vehicles for ${compact(other.repositioning_cost_usd)} and
            leaves {compact(other.expected_unserved_if_q90_hits)} trips unserved if demand is high.
          </p>
        </div>
      </div>

      <ol className="grid gap-2 border border-ink/10 bg-paper p-3 text-[13px] leading-snug sm:grid-cols-3">
        <li className="flex gap-2"><b className="flex size-5 flex-none items-center justify-center bg-ink text-[11px] text-white">1</b>
          <span><b>Send.</b> Each checked zone receives the listed number of idle vehicles.</span></li>
        <li className="flex gap-2"><b className="flex size-5 flex-none items-center justify-center bg-ink text-[11px] text-white">2</b>
          <span><b>Be there, then stay.</b> Vehicles must be in the zone by the first time, and wait for rides until the second, when the expected shortage ends.</span></li>
        <li className="flex gap-2"><b className="flex size-5 flex-none items-center justify-center bg-ink text-[11px] text-white">3</b>
          <span><b>Unchecked = not covered.</b> No vehicle goes there. Nothing is dispatched for real: your decision is recorded.</span></li>
      </ol>

      <div className="border border-ink/10 bg-paper">
        <div className="grid grid-cols-[28px_minmax(0,1fr)_64px_92px_92px] items-center gap-3 border-b border-ink/10 px-3 py-2 font-mono text-[10px] tracking-[0.06em] text-muted-foreground uppercase">
          <span /><span>Zone · why</span><span className="text-right">Send</span><span>In zone by</span><span>Stay until</span>
        </div>
        <ul className="max-h-[360px] overflow-y-auto">
          {actions.map((a) => {
            const isPending = a.status === "pending_approval";
            return (
              <li key={a.action_id}>
                <label className={cn("grid grid-cols-[28px_minmax(0,1fr)_64px_92px_92px] items-center gap-3 border-b border-ink/5 px-3 py-2.5 transition-[background-color,opacity] duration-150",
                  isPending ? "cursor-pointer hover:bg-cab/10" : "cursor-default", isPending && !picked.has(a.action_id) && "opacity-45")}>
                  {isPending ? (
                    <input type="checkbox" checked={picked.has(a.action_id)} onChange={() => toggle(a.action_id)} disabled={busy}
                      className="size-4 accent-[var(--dv-ink)]" aria-label={`Include ${a.zone_name}`} />
                  ) : (
                    <span className={cn("flex size-4 items-center justify-center", a.status === "approved" ? "bg-positive text-white" : "bg-ink/15")}>
                      {a.status === "approved" && <Check className="size-3" strokeWidth={3} />}
                    </span>
                  )}
                  <span className="min-w-0">
                    <span className="block truncate text-label font-semibold">{a.zone_name}</span>
                    <span className="block truncate text-[12px] text-muted-foreground">
                      {gapOf(a.zone_id) != null && <>short by up to <b className="text-ink">{num(gapOf(a.zone_id)!)}</b> pickups/h · </>}peak {num(a.q50)}–{num(a.q90)}/h
                    </span>
                  </span>
                  <span className="dv-number text-right text-[18px]">{a.vehicles}<span className="ml-0.5 text-[11px] font-normal text-muted-foreground">veh</span></span>
                  <span className="font-mono text-[12px]">{hh(String(a.window_start))}</span>
                  <span className="font-mono text-[12px] text-muted-foreground">{hh(String(a.window_end))}</span>
                </label>
              </li>
            );
          })}
        </ul>

        {!decided ? (
          <div className="flex flex-col gap-2.5 border-t border-ink/10 p-3">
            <p className="text-label">
              {sel.length ? <>You are about to send <b>{num(sum(sel.map((a) => a.vehicles)))} vehicles</b> to <b>{sel.length} zone{sel.length > 1 ? "s" : ""}</b>,
                first arrivals by <b>{hh(String(sel[0].window_start))}</b>, for about <b>${compact(sum(sel.map((a) => a.vehicles)) * sim.cost_per_reposition_usd)}</b> of repositioning.</>
                : <>No zone selected: approving is disabled. Reject the plan to record that nothing moves.</>}
              {skipped.length > 0 && <span className="text-muted-foreground"> Not covered: {skipped.map((a) => a.zone_name).join(", ")}.</span>}
            </p>
            <div className="flex flex-wrap items-center gap-3">
            <Button variant="approve" disabled={busy || sel.length === 0}
              onClick={() => submit(sel.map((a) => a.action_id), pending.filter((a) => !picked.has(a.action_id)).map((a) => a.action_id))}>
              {busy ? "Recording your decision…" : <><Check />Approve: send {num(sum(sel.map((a) => a.vehicles)))} vehicles</>}
            </Button>
            <Button variant="reject" onClick={() => submit([], pending.map((a) => a.action_id))} disabled={busy}>Reject the whole plan</Button>
            <span className="text-[12px] text-muted-foreground">Logged in ClickHouse and scored in Langfuse. Sandbox: no driver is dispatched.</span>
            </div>
          </div>
        ) : (
          <div className="flex items-center gap-2 border-t border-ink/10 p-3 text-label">
            <span className={cn("size-2 flex-none", approved.length ? "bg-positive" : "bg-negative")} />
            {approved.length
              ? <span><b>Approved.</b> {num(sum(approved.map((a) => a.vehicles)))} vehicles go to {approved.length} zone{approved.length > 1 ? "s" : ""}{actions.length > approved.length && `, ${actions.length - approved.length} not covered`}. In production this goes to drivers; here it is recorded only.</span>
              : <span><b>Plan rejected.</b> Nothing will move.</span>}
          </div>
        )}
      </div>

      <div>
        {log.length > 0 && <More title="Simulated dispatch log">
          <div className="flex flex-col gap-0.5 font-mono text-[12px] text-ink/70">{log.map((l, i) => <span key={i}>{l}</span>)}</div>
        </More>}
        <More title="Why the copilot chose this plan">
          <div className="flex flex-col gap-2 text-[13px] leading-relaxed text-ink/80">
            <p>{d.rationale}</p>
            <ul className="mt-1 flex flex-col gap-0.5 text-muted-foreground">{(d.assumptions ?? sim.assumptions).map((a: string) => <li key={a}>· {a}</li>)}</ul>
          </div>
        </More>
      </div>
    </div>
  );
}

function Fact({ label, value, hint }: { label: string; value: string; hint: string }) {
  return (
    <div className="border-l-2 border-cab pl-3">
      <div className="font-mono text-[10px] tracking-[0.06em] text-muted-foreground uppercase">{label}</div>
      <div className="dv-number text-[22px] leading-tight">{value}</div>
      <div className="text-[12px] text-muted-foreground">{hint}</div>
    </div>
  );
}

/* ------------------------------------------------------------------ 3. trust */

export function Trust({ v, backtest, sim, focus }: { v: MissionView; backtest: any; sim: Sim; focus?: string }) {
  const ev = v.evaluation;
  const used = (v.forecast?.model ?? "").replace("mistralai/", "");
  const p = backtest?.benchmark?.[used] ?? backtest?.pooled;   // numbers for the model this mission used
  const o = v.outcome;
  const rows = useMemo(() => zoneRows(v, sim), [v, sim]);
  const sel = rows.find((r) => r.zone.zone_id === focus) ?? [...rows].sort((a, b) => b.q90 - a.q90)[0];

  return (
    <div className="flex flex-col gap-4">
      <div className="grid gap-3 md:grid-cols-3">
        <Card title="Forecast reliability" by="Evaluation Agent · this run">
          {ev ? <>
            <Badge variant={RISK[ev.risk_level]}>risk {ev.risk_level}</Badge>
            <p className="mt-2 line-clamp-4 text-[13px] leading-snug text-ink/80">{ev.narrative}</p>
            {v.gate && v.gate.route !== "proceed" && <p className="mt-2 text-[12px] font-semibold">→ escalated to a human before deciding</p>}
          </> : <p className="text-[13px] text-muted-foreground">Pending…</p>}
        </Card>
        <Card title="Timestral vs baseline" by={p ? `${used || "Backtest"} · ${num(p.points)} zone-hours` : "Backtest"}>
          {p ? <>
            <div className="dv-number text-[28px] leading-none">{signedPct(p.skill_wape, 1)}</div>
            <p className="mt-1 text-[13px] text-ink/80">less error than “same hour last week” (WAPE {pct(p.wape, 1)} vs {pct(p.naive_wape, 1)}).</p>
            <p className="mt-1 text-[13px] text-ink/80">Q90 covered <b>{pct(p.q90_coverage)}</b> of real hours (target 90%).</p>
          </> : <p className="text-[13px] text-muted-foreground">Loading…</p>}
        </Card>
        <Card title="Every step is traced" by="Langfuse · this mission">
          <p className="text-[13px] text-ink/80">Each agent step, Mistral call, SQL query and Timestral run, with latency and cost.</p>
          <p className="mt-1 font-mono text-[12px]">{v.latency_s != null ? `${v.latency_s}s` : "…"} · {v.cost_usd != null ? `$${v.cost_usd.toFixed(4)} LLM` : "…"}</p>
          {v.trace_url && <Button asChild variant="glass" size="sm" className="mt-auto w-fit"><a href={v.trace_url} target="_blank" rel="noreferrer">Open trace <ExternalLink /></a></Button>}
        </Card>
      </div>

      <div>
        {ev && <More title="Reliability per zone">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] text-label">
              <thead><tr className="border-b border-ink/10 text-left font-mono text-[10px] tracking-[0.06em] text-muted-foreground uppercase">
                <th className="py-2 font-medium">Zone</th><th className="text-right font-medium">Range width</th>
                <th className="text-right font-medium">Unusual last day</th><th className="text-right font-medium">Past error</th><th className="text-right font-medium">Past Q90 hit rate</th></tr></thead>
              <tbody>{ev.zones.map((z: any) => (
                <tr key={z.zone_id} className="border-b border-ink/5">
                  <td className="py-1.5">{z.zone_name}</td>
                  <td className="dv-number text-right">{pct(z.interval_ratio)}</td>
                  <td className={cn("dv-number text-right", z.anomaly_score >= 0.3 && "text-negative")}>{pct(z.anomaly_score)}</td>
                  <td className="dv-number text-right">{pct(z.past_wape, 1)}</td>
                  <td className={cn("dv-number text-right", z.past_q90_coverage != null && z.past_q90_coverage < 0.8 && "text-negative")}>{pct(z.past_q90_coverage)}</td>
                </tr>))}</tbody>
            </table>
          </div>
          {ev.warnings?.length > 0 && <ul className="mt-3 flex flex-col gap-1 text-[12px] text-ink/75">{ev.warnings.slice(0, 6).map((w: string) => <li key={w}>· {w}</li>)}</ul>}
        </More>}
        {backtest && <More title="Backtest day by day">
          <DayBars rows={backtest.by_day} />
          <p className="mt-2 text-[12px] text-muted-foreground">Timestral loses only on 27–28 June, an unseen demand shock (+52% vs the previous Saturday, coinciding with Pride weekend). Reported, not hidden.</p>
        </More>}
        {o?.available && <More title="Hindsight: what actually happened (computed after the decision, never shown to the agents)">
          <div className="flex flex-col gap-4">
            <div className="grid gap-3 sm:grid-cols-4">
              <Fact label="Forecast error" value={pct(o.wape, 1)} hint={`baseline ${pct(o.naive_wape, 1)}`} />
              <Fact label="Hours under Q90" value={pct(o.q90_coverage)} hint="target 90%" />
              <Fact label="Actual pickups" value={compact(o.actual_pickups)} hint={`forecast ${compact(o.q50_pickups)}`} />
              <Fact label="Trips recovered" value={compact(o.decision_impact?.trips_recovered)} hint="by the plan (simulated)" />
            </div>
            {o.q90_coverage < 0.75 && <p className="flex gap-2 text-[13px]"><AlertTriangle className="mt-0.5 size-4 flex-none text-negative" />Demand broke above the forecast range: an honest miss, and the reason the plan goes through a human.</p>}
            {sel && <div>
              <div className="mb-1 flex flex-wrap items-center justify-between gap-2"><span className="text-label font-semibold">{sel.zone.zone_name}</span><Legend actual /></div>
              <FanChart key={sel.zone.zone_id + "a"} ts={sel.zone.ts} q10={sel.zone.q10} q50={sel.zone.q50} q90={sel.zone.q90} naive={sel.zone.naive} actual={o.actual_by_zone?.[sel.zone.zone_id]} height={220} />
            </div>}
            {o.decision_impact && <Bars rows={[
              { label: "No move", value: o.decision_impact.unserved_no_action, tone: "muted" },
              { label: `Other plan (${o.decision_impact.chosen === "q90" ? "Q50" : "Q90"})`, value: o.decision_impact.unserved_other_plan, tone: "naive" },
              { label: `This plan (${o.decision_impact.chosen.toUpperCase()})`, value: o.decision_impact.unserved_chosen_plan, tone: "cab" },
            ]} format={(x) => `${compact(x)} unserved`} />}
          </div>
        </More>}
      </div>
    </div>
  );
}

function Card({ title, by, children }: { title: string; by: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col border border-ink/10 bg-paper p-4">
      <div className="text-label font-bold">{title}</div>
      <div className="mb-2.5 font-mono text-[10px] tracking-[0.04em] text-muted-foreground uppercase">{by}</div>
      {children}
    </div>
  );
}

function DayBars({ rows }: { rows: any[] }) {
  const max = Math.max(...rows.flatMap((r) => [r.wape, r.naive_wape])) * 1.05;
  return (
    <div>
      <div className="flex h-32 items-end gap-1.5">
        {rows.map((r) => (
          <div key={r.day} className="flex h-full flex-1 flex-col justify-end" title={`${r.day} · Timestral ${pct(r.wape, 1)} · baseline ${pct(r.naive_wape, 1)}`}>
            <div className="flex h-full items-end gap-[2px]">
              <div className={cn("flex-1", r.wape > r.naive_wape ? "bg-negative" : "bg-cab")} style={{ height: `${(r.wape / max) * 100}%` }} />
              <div className="flex-1 bg-naive/45" style={{ height: `${(r.naive_wape / max) * 100}%` }} />
            </div>
            <div className="mt-1 text-center font-mono text-[10px] text-muted-foreground">{String(r.day).slice(8, 10)}</div>
          </div>
        ))}
      </div>
      <div className="mt-2 flex flex-wrap gap-4 font-mono text-[11px] text-muted-foreground">
        <span className="flex items-center gap-1.5"><span className="size-2.5 bg-cab" />Timestral error</span>
        <span className="flex items-center gap-1.5"><span className="size-2.5 bg-naive/45" />Baseline error</span>
        <span className="flex items-center gap-1.5"><span className="size-2.5 bg-negative" />day lost to baseline</span>
      </div>
    </div>
  );
}
