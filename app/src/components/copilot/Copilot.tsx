import { useEffect, useMemo, useState } from "react";
import { ExternalLink, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { compact, day, get, num, signedPct } from "@/lib/api";
import { busy, useMission } from "@/lib/mission";
import { DEFAULT_SIM, type Sim } from "@/lib/derive";
import MissionChat from "./MissionChat";
import ZoneMap from "./ZoneMap";
import { Decision, Forecast, Section, Trust } from "./Stages";

const SECTIONS = [
  { id: "forecast", n: "1", title: "Forecast", lead: "Where demand goes in the next 24 hours, with a range for every zone." },
  { id: "decision", n: "2", title: "Decision", lead: "What the copilot proposes. You choose what moves." },
  { id: "trust", n: "3", title: "Trust", lead: "How reliable this is, how it compares to a baseline, and the full trace." },
];

export default function Copilot() {
  const { view: v, start, reset, setView } = useMission();
  const [sim, setSim] = useState<Sim>(DEFAULT_SIM);
  const [health, setHealth] = useState<any>(null);
  const [backtest, setBacktest] = useState<any>(null);
  const [focus, setFocus] = useState<string>();
  const [active, setActive] = useState("forecast");
  const [asOf, setAsOf] = useState("2015-06-27T00:00:00Z");
  const [chatOpen, setChatOpen] = useState(true);

  useEffect(() => {
    get("/api/health").then((h) => { setHealth(h); h.sim && setSim(h.sim); }).catch(() => setHealth({ ok: false }));
    get("/api/backtests").then(setBacktest).catch(() => {});
  }, []);
  useEffect(() => { if (v.as_of) setAsOf(v.as_of.replace("+00:00", "Z")); }, [v.as_of]);
  useEffect(() => {
    const obs = new IntersectionObserver((es) => es.forEach((e) => e.isIntersecting && setActive(e.target.id)),
      { rootMargin: "-35% 0px -60% 0px" });
    SECTIONS.forEach((s) => { const el = document.getElementById(s.id); el && obs.observe(el); });
    return () => obs.disconnect();
  }, [v.mission_id, v.status]);

  const started = v.status !== "idle";
  const ready: Record<string, boolean> = {
    forecast: !!(v.forecast && v.data),
    decision: !!(v.decision && v.actions),
    trust: !!v.evaluation,
  };
  const failed = v.status === "failed" || v.status === "stopped";
  const ask = (i: any) => { setFocus(undefined); start(i); window.scrollTo({ top: 0, behavior: "smooth" }); };

  return (
    <div className={cn("grid items-start gap-6 transition-[grid-template-columns] duration-300 ease-[var(--ease-out)]",
      chatOpen ? "lg:grid-cols-[380px_minmax(0,1fr)] 2xl:grid-cols-[420px_minmax(0,1fr)]" : "lg:grid-cols-[44px_minmax(0,1fr)]")}>
      <MissionChat view={v} onAsk={ask} asOf={asOf} setAsOf={setAsOf} collapsed={!chatOpen} onToggle={() => setChatOpen((o) => !o)}
        className={cn("lg:sticky lg:top-[80px] lg:h-[calc(100dvh-100px)]", chatOpen ? "h-[78dvh]" : "h-auto")} />

      <div className="flex min-w-0 flex-col gap-6">
        {!started ? <Overview asOf={asOf} health={health} /> : (
          <>
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <span className="dv-kicker text-[10px] text-muted-foreground">Scenario · tomorrow is {v.as_of ? `${day(v.as_of)} 2015` : "…"}</span>
                <h1 className="mt-0.5 text-[24px] leading-[1.1] font-bold tracking-[-0.035em]">{v.question}</h1>
              </div>
              <Button variant="ghost" size="sm" onClick={reset} disabled={busy(v)}><RotateCcw />New question</Button>
            </div>

            <nav className="sticky top-16 z-30 flex border border-ink/10 bg-ground/90 backdrop-blur-md">
              {SECTIONS.map((s) => (
                <a key={s.id} href={`#${s.id}`} className={cn("flex flex-1 items-center gap-2 border-b-[3px] px-3 py-2.5 transition-colors duration-150",
                  active === s.id ? "border-ink" : "border-transparent hover:border-ink/20")}>
                  <span className={cn("flex size-5 items-center justify-center text-[11px] font-black transition-colors duration-200", ready[s.id] ? "bg-cab text-ink" : "bg-ink/10 text-ink/40")}>{s.n}</span>
                  <span className={cn("text-label font-semibold", !ready[s.id] && "text-ink/40")}>{s.title}</span>
                </a>
              ))}
            </nav>

            {failed && (
              <div className="border-2 border-negative bg-paper p-4">
                <div className="dv-kicker text-negative">Mission {v.status}</div>
                <p className="mt-1 text-body">{v.stop_reason || v.error || v.events.find((e) => e.step === 99)?.summary}</p>
              </div>
            )}

            <div className="flex flex-col gap-10">
              <Section {...SECTIONS[0]} ready={ready.forecast} waiting="Pulling history and forecasting every zone…">
                <Forecast v={v} sim={sim} focus={focus} setFocus={setFocus} />
              </Section>
              <Section {...SECTIONS[1]} ready={ready.decision} waiting="The copilot is weighing the median case against the high case…">
                <Decision v={v} sim={sim} setView={setView} />
              </Section>
              <Section {...SECTIONS[2]} ready={ready.trust} waiting="Checking reliability…">
                <Trust v={v} backtest={backtest} sim={sim} focus={focus} />
              </Section>
            </div>
          </>
        )}
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- before any question */

function Overview({ asOf, health }: { asOf: string; health: any }) {
  const [h, setH] = useState<any>(null);
  const [err, setErr] = useState("");
  const [focus, setFocus] = useState<string>();
  useEffect(() => {
    setH(null); setErr("");
    get(`/api/hotspots?as_of=${encodeURIComponent(asOf)}`).then(setH).catch((e) => setErr(String(e.message || e)));
  }, [asOf]);
  const values = useMemo(() => (h?.zones ?? []).map((z: any) => ({ zone_id: z.zone_id, value: z.q50, surge: z.surge })), [h]);
  const vsWeek = h ? h.total_q50 / h.total_last_week - 1 : 0;

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="dv-kicker text-muted-foreground">Tomorrow · {day(asOf)} 2015</div>
          <h1 className="mt-2 text-hero">Where NYC will <span className="dv-hl">ride.</span></h1>
        </div>
        {health && <div className="flex gap-4 font-mono text-[11px] text-muted-foreground">
          <Dot on={health.mistral} label="Mistral Large 4" /><Dot on={health.ok} label="Timestral" /><Dot on={health.langfuse} label="Langfuse" />
        </div>}
      </div>

      <div className="grid grid-cols-3 border border-ink/10 bg-paper">
        <Kpi label="Pickups expected" value={h ? compact(h.total_q50) : "…"} hint={h ? `median · range ${compact(h.total_q10)}–${compact(h.total_q90)}` : ""} />
        <Kpi label="vs same day last week" value={h ? signedPct(vsWeek, 1) : "…"} hint={h ? `${compact(h.total_last_week)} last week` : ""} />
        <Kpi label="Zones forecast" value={h ? num(h.zones.length) : "…"} hint={h ? h.model.replace("mistralai/", "") : ""} />
      </div>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_260px]">
        <div className="relative">
          <ZoneMap values={values} onPick={setFocus} active={focus} className="h-[500px]" />
          {!h && !err && <div className="absolute inset-0 flex items-center justify-center bg-paper/60 font-mono text-[12px]"><span className="pulse-dot mr-2 size-2 bg-cab" />Timestral is forecasting every active zone…</div>}
          {err && <div className="absolute inset-0 flex items-center justify-center bg-paper/80 p-6 text-center text-label text-negative">{err}</div>}
        </div>
        <div className="border border-ink/10 bg-paper p-4">
          <div className="dv-kicker mb-3 text-[10px] text-muted-foreground">Busiest zones tomorrow</div>
          <ol className="flex flex-col">
            {(h?.zones ?? []).slice(0, 8).map((z: any, i: number) => (
              <li key={z.zone_id}><button onClick={() => setFocus(z.zone_id)}
                className={cn("grid w-full grid-cols-[16px_minmax(0,1fr)_auto] items-baseline gap-2 border-b border-ink/5 py-1.5 text-left transition-colors duration-150 hover:bg-cab/10", focus === z.zone_id && "bg-cab/20")}>
                <span className="font-mono text-[11px] text-muted-foreground">{i + 1}</span>
                <span className="truncate text-label font-semibold">{z.zone_name}</span>
                <span className="dv-number text-label">{compact(z.q50)}</span></button></li>
            ))}
          </ol>
          <p className="mt-3 text-[12px] text-muted-foreground">Ask the copilot on the left to turn this into a repositioning plan.</p>
          {h?.trace_url && <a href={h.trace_url} target="_blank" rel="noreferrer" className="mt-2 flex items-center gap-1 font-mono text-[11px] text-muted-foreground hover:text-ink">Forecast traced in Langfuse <ExternalLink className="size-3" /></a>}
        </div>
      </div>
    </div>
  );
}

function Kpi({ label, value, hint }: { label: string; value: React.ReactNode; hint?: React.ReactNode }) {
  return (
    <div className="border-r border-ink/10 px-4 py-3 last:border-r-0">
      <div className="font-mono text-[10px] tracking-[0.06em] text-muted-foreground uppercase">{label}</div>
      <div className="dv-number mt-1 text-[28px] leading-none">{value}</div>
      {hint && <div className="mt-1.5 text-[12px] text-muted-foreground">{hint}</div>}
    </div>
  );
}

function Dot({ on, label }: { on: boolean; label: string }) {
  return <span className="flex items-center gap-1.5"><span className={cn("size-1.5", on ? "bg-positive" : "bg-negative")} />{label}</span>;
}
