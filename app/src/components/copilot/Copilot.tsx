import { useEffect, useMemo, useState } from "react";
import { ExternalLink, RotateCcw, TrendingUp } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { compact, day, get, num, signedPct } from "@/lib/api";
import { busy, useMission } from "@/lib/mission";
import { DEFAULT_SIM, type Sim } from "@/lib/derive";
import MissionChat from "./MissionChat";
import ZoneMap from "./ZoneMap";
import { Approve, Identify, Measure, Recommend, Stage, Understand } from "./Stages";

const JOURNEY = [
  { id: "understand", n: "01", title: "Understand the situation", short: "Understand", q: "What is demand expected to look like tomorrow?" },
  { id: "identify", n: "02", title: "Identify where action is needed", short: "Identify", q: "Which zones will be underserved or spike?" },
  { id: "recommend", n: "03", title: "Get a recommendation", short: "Recommend", q: "Where should I reposition taxis, and how many?" },
  { id: "approve", n: "04", title: "Review and approve", short: "Approve", q: "Does this recommendation make operational sense?" },
  { id: "measure", n: "05", title: "Measure performance", short: "Measure", q: "Was the forecast accurate? Did the recommendation help?" },
];

export default function Copilot() {
  const { view: v, start, reset, setView } = useMission();
  const [sim, setSim] = useState<Sim>(DEFAULT_SIM);
  const [health, setHealth] = useState<any>(null);
  const [backtest, setBacktest] = useState<any>(null);
  const [focus, setFocus] = useState<string>();
  const [active, setActive] = useState("understand");
  const [asOf, setAsOf] = useState("2015-06-27T00:00:00Z");

  useEffect(() => {
    get("/api/health").then((h) => { setHealth(h); h.sim && setSim(h.sim); }).catch(() => setHealth({ ok: false }));
    get("/api/backtests").then(setBacktest).catch(() => {});
  }, []);
  useEffect(() => { if (v.as_of) setAsOf(v.as_of.replace("+00:00", "Z")); }, [v.as_of]);

  useEffect(() => {
    const obs = new IntersectionObserver((es) => es.forEach((e) => e.isIntersecting && setActive(e.target.id)),
      { rootMargin: "-35% 0px -60% 0px" });
    JOURNEY.forEach((s) => { const el = document.getElementById(s.id); el && obs.observe(el); });
    return () => obs.disconnect();
  }, [v.mission_id, v.status]);

  const started = v.status !== "idle";
  const done = !busy(v);
  const ready: Record<string, boolean> = {
    understand: !!(v.forecast && v.data),
    identify: !!(v.forecast && v.evaluation),
    recommend: !!v.decision,
    approve: !!(v.decision && v.actions),
    measure: !!v.outcome || (done && !!v.decision),
  };
  const failed = v.status === "failed" || v.status === "stopped";
  const ask = (i: any) => { setFocus(undefined); start(i); window.scrollTo({ top: 0, behavior: "smooth" }); };

  return (
    <div className="grid items-start gap-6 lg:grid-cols-[400px_minmax(0,1fr)] xl:grid-cols-[440px_minmax(0,1fr)]">
      <MissionChat view={v} onAsk={ask} asOf={asOf} setAsOf={setAsOf}
        className="h-[78dvh] lg:sticky lg:top-[88px] lg:h-[calc(100dvh-112px)]" />

      <div className="flex min-w-0 flex-col gap-6">
        {!started ? <Overview asOf={asOf} health={health} backtest={backtest} /> : (
          <>
            <div className="flex flex-col gap-2">
              <div className="flex items-center justify-between gap-3">
                <span className="dv-kicker text-muted-foreground">Mission {v.mission_id ?? "…"}{v.as_of && <> · now = {day(v.as_of)} 2015 · 00:00 UTC</>}</span>
                <Button variant="ghost" size="sm" onClick={reset} disabled={busy(v)}><RotateCcw />Overview</Button>
              </div>
              <h1 className="text-[30px] leading-[1.06] font-bold tracking-[-0.04em] sm:text-[38px]">{v.question}</h1>
            </div>

            <nav className="sticky top-16 z-30 border border-ink/10 bg-ground/90 backdrop-blur-md">
              <ol className="flex overflow-x-auto">
                {JOURNEY.map((s) => (
                  <li key={s.id} className="flex-1">
                    <a href={`#${s.id}`} className={cn("flex min-w-[120px] items-center gap-2 border-b-[3px] px-3 py-2.5 transition-colors",
                      active === s.id ? "border-ink" : "border-transparent hover:border-ink/20")}>
                      <span className={cn("flex size-6 items-center justify-center text-[11px] font-black transition-colors", ready[s.id] ? "bg-cab text-ink" : "bg-ink/10 text-ink/40")}>{s.n}</span>
                      <span className={cn("truncate text-label font-semibold", !ready[s.id] && "text-ink/40")}>{s.short}</span>
                    </a>
                  </li>
                ))}
              </ol>
            </nav>

            {failed && (
              <div className="border-2 border-negative bg-paper p-5">
                <div className="dv-kicker text-negative">Mission {v.status}</div>
                <p className="mt-1 text-body">{v.stop_reason || v.error || v.events.find((e) => e.step === 99)?.summary}</p>
              </div>
            )}
            <div className="flex flex-col gap-14">
              <Stage id="understand" {...pick(0)} ready={ready.understand} waiting="Data Agent and Timestral are building tomorrow's picture…">
                <Understand v={v} focus={focus} setFocus={setFocus} />
              </Stage>
              <Stage id="identify" {...pick(1)} ready={ready.identify} waiting="Evaluation Agent is scoring risk per zone…">
                <Identify v={v} sim={sim} focus={focus} setFocus={setFocus} />
              </Stage>
              <Stage id="recommend" {...pick(2)} ready={ready.recommend} waiting="Decision Agent is weighing Q50 against Q90…">
                <Recommend v={v} sim={sim} />
              </Stage>
              <Stage id="approve" {...pick(3)} ready={ready.approve} waiting="Waiting for a proposal to review…">
                <Approve v={v} sim={sim} setView={setView} />
              </Stage>
              <Stage id="measure" {...pick(4)} ready={ready.measure} waiting="Scored against actuals once the decision is stored…">
                <Measure v={v} backtest={backtest} focus={focus} setFocus={setFocus} sim={sim} />
              </Stage>
            </div>
          </>
        )}
      </div>
    </div>
  );
}

function pick(i: number) {
  const s = JOURNEY[i];
  return { n: s.n, title: s.title, question: s.q };
}

/* ---------------------------------------------------------------- overview (before any question) */

function Overview({ asOf, health, backtest }: { asOf: string; health: any; backtest: any }) {
  const [h, setH] = useState<any>(null);
  const [err, setErr] = useState("");
  const [focus, setFocus] = useState<string>();
  useEffect(() => {
    setH(null); setErr("");
    get(`/api/hotspots?as_of=${encodeURIComponent(asOf)}`).then(setH).catch((e) => setErr(String(e.message || e)));
  }, [asOf]);

  const values = useMemo(() => (h?.zones ?? []).map((z: any) => ({ zone_id: z.zone_id, value: z.q50, surge: z.surge })), [h]);
  const rising = useMemo(() => (h?.zones ?? []).filter((z: any) => z.last_week > 300 && z.surge != null)
    .sort((a: any, b: any) => b.surge - a.surge).slice(0, 6), [h]);
  const vsWeek = h ? h.total_q50 / h.total_last_week - 1 : 0;
  const p = backtest?.pooled;

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="dv-kicker rise-in text-muted-foreground">Overview · {day(asOf)} 2015 · next 24 h</div>
          <h1 className="rise-in mt-2 text-hero" style={{ ["--i" as any]: 1 }}>Tomorrow in <span className="dv-hl">NYC.</span></h1>
        </div>
        {health && <div className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-[11px] text-muted-foreground">
          <Dot on={health.mistral} label={health.orchestrator_model ?? "Mistral"} />
          <Dot on={health.ok} label="Timestral · ClickHouse" />
          <Dot on={health.langfuse} label="Langfuse" />
        </div>}
      </div>

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Kpi accent label="Predicted pickups · Q50" value={h ? compact(h.total_q50) : "…"} hint={h && <>range {compact(h.total_q10)} – {compact(h.total_q90)}</>} />
        <Kpi label="vs same day last week" value={h ? signedPct(vsWeek, 1) : "…"} hint={h && <>{compact(h.total_last_week)} pickups last week</>} />
        <Kpi label="Zones forecast" value={h ? num(h.zones.length) : "…"} hint={h && <>{h.model.replace("mistralai/", "")}{h.cached ? " · cached" : ""}</>} />
        <Kpi label="Backtest skill vs naive" value={p ? signedPct(p.skill_wape, 1) : "…"} hint={p && <>Q90 coverage {Math.round(p.q90_coverage * 100)}%</>} />
      </div>

      <div className="grid gap-4 2xl:grid-cols-[minmax(0,1fr)_320px]">
        <div className="relative">
          <ZoneMap values={values} onPick={setFocus} active={focus} className="h-[520px]" />
          {!h && !err && <div className="absolute inset-0 flex items-center justify-center bg-paper/60 font-mono text-[12px]"><span className="pulse-dot mr-2 size-2 bg-cab" />Timestral is forecasting every active zone…</div>}
          {err && <div className="absolute inset-0 flex items-center justify-center bg-paper/80 p-6 text-center text-label text-negative">{err}</div>}
        </div>
        <div className="grid gap-4 sm:grid-cols-2 2xl:grid-cols-1">
          <div className="border border-ink/10 bg-paper p-4">
            <div className="dv-kicker mb-3 text-muted-foreground">Hotspots · highest Q50</div>
            <ol className="flex flex-col gap-1.5">
              {(h?.zones ?? []).slice(0, 7).map((z: any, i: number) => (
                <li key={z.zone_id}><button onClick={() => setFocus(z.zone_id)} className={cn("grid w-full grid-cols-[18px_1fr_auto] items-baseline gap-2 text-left hover:underline", focus === z.zone_id && "dv-hl")}>
                  <span className="font-mono text-[11px] text-muted-foreground">{i + 1}</span>
                  <span className="truncate text-label font-semibold">{z.zone_name}</span>
                  <span className="dv-number text-label">{compact(z.q50)}</span></button></li>
              ))}
            </ol>
          </div>
          <div className="border border-ink/10 bg-paper p-4">
            <div className="dv-kicker mb-3 flex items-center gap-1.5 text-muted-foreground"><TrendingUp className="size-3.5" />Unusual rises vs last week</div>
            <ol className="flex flex-col gap-1.5">
              {rising.map((z: any) => (
                <li key={z.zone_id}><button onClick={() => setFocus(z.zone_id)} className="grid w-full grid-cols-[1fr_auto] items-baseline gap-2 text-left hover:underline">
                  <span className="truncate text-label">{z.zone_name}</span>
                  <span className={cn("dv-number text-label", z.surge > 0.15 ? "text-negative" : "")}>{signedPct(z.surge)}</span></button></li>
              ))}
            </ol>
          </div>
        </div>
      </div>
      {h?.trace_url && <a href={h.trace_url} target="_blank" rel="noreferrer" className="flex w-fit items-center gap-1 font-mono text-[11px] text-muted-foreground hover:text-ink">Timestral call traced in Langfuse <ExternalLink className="size-3" /></a>}
    </div>
  );
}

function Kpi({ label, value, hint, accent }: { label: string; value: React.ReactNode; hint?: React.ReactNode; accent?: boolean }) {
  return (
    <div className={cn("rise-in border p-4", accent ? "border-ink bg-cab" : "border-ink/10 bg-paper")}>
      <div className="dv-kicker text-ink/60">{label}</div>
      <div className="dv-number mt-1 text-[32px] leading-none">{value}</div>
      {hint && <div className="mt-2 text-label text-ink/65">{hint}</div>}
    </div>
  );
}

function Dot({ on, label }: { on: boolean; label: string }) {
  return <span className="flex items-center gap-1.5"><span className={cn("size-2", on ? "bg-positive" : "bg-negative")} />{label}</span>;
}
