import { useEffect, useRef, useState } from "react";
import { AlertTriangle, ArrowRight, ArrowUp, Check, ChevronRight, ExternalLink, Loader2, PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { day, hh, num } from "@/lib/api";
import { busy, type AgentEvent, type MissionInput, type MissionView } from "@/lib/mission";

/* Each agent, as the operator should read it. */
const STEPS = [
  { step: 1, label: "Understand the question", who: "Orchestrator · Mistral Large 4" },
  { step: 2, label: "Pull demand history", who: "Data Agent · ClickHouse" },
  { step: 3, label: "Forecast the next 24 hours", who: "Forecast Agent · Timestral" },
  { step: 4, label: "Check how reliable it is", who: "Evaluation Agent · Mistral Large 4" },
  { step: 5, label: "Decide whether to go on", who: "Orchestrator · Mistral Large 4" },
  { step: 6, label: "Draft the repositioning plan", who: "Decision Agent · Mistral Large 4" },
];

export const SCENARIOS = [
  { as_of: "2015-06-27T00:00:00Z", label: "Sat 27 Jun 2015", note: "demand shock" },
  { as_of: "2015-06-18T00:00:00Z", label: "Thu 18 Jun 2015", note: "normal day" },
  { as_of: "2015-06-19T00:00:00Z", label: "Fri 19 Jun 2015", note: "weekend eve" },
];

export const SUGGESTIONS = [
  "Prepare Manhattan for tomorrow's demand.",
  "Which zones will be underserved or spike tomorrow?",
  "Should we reposition taxis to JFK and LaGuardia tomorrow?",
];

export default function MissionChat({ view, onAsk, asOf, setAsOf, className, collapsed, onToggle }: {
  view: MissionView; onAsk: (i: MissionInput) => void; asOf: string; setAsOf: (s: string) => void; className?: string;
  collapsed?: boolean; onToggle?: () => void;
}) {
  const [fleet, setFleet] = useState(300);
  const [model, setModel] = useState("209M");
  const scroller = useRef<HTMLDivElement>(null);
  const working = busy(view);
  const started = view.status !== "idle";
  const ask = (question: string) => onAsk({ question, as_of: asOf, fleet_available: fleet, model_size: model });

  useEffect(() => {   // follow progress; once the answer lands, show its top (the key figures)
    const el = scroller.current;
    if (!el) return;
    const t = setTimeout(() => {   // after the step list has collapsed (220 ms)
      const card = el.querySelector<HTMLElement>("[data-answer]");
      el.scrollTo({ top: card ? card.offsetTop - 16 : el.scrollHeight, behavior: "smooth" });
    }, 380);
    return () => clearTimeout(t);
  }, [view.events.length, !!view.decision, view.status]);

  if (collapsed) {
    return (
      <section aria-label="Copilot (collapsed)" className={cn("flex flex-col items-center gap-4 border border-ink/15 bg-paper py-3", className)}>
        <button onClick={onToggle} aria-label="Open the copilot" title="Open the copilot"
          className="flex size-9 items-center justify-center transition-[background-color,transform] duration-150 hover:bg-cab/20 active:scale-95">
          <PanelLeftOpen className="size-4" />
        </button>
        <span className={cn("size-1.5", working ? "pulse-dot bg-cab" : "bg-positive")} />
        <span className="text-[13px] font-bold tracking-[-0.01em] [writing-mode:vertical-rl] rotate-180">Copilot</span>
      </section>
    );
  }

  return (
    <section aria-label="Copilot" className={cn("flex min-h-0 flex-col border border-ink/15 bg-paper", className)}>
      <header className="flex h-12 flex-none items-center gap-2.5 border-b border-ink/10 px-4">
        <span className="grid grid-cols-3 gap-[2px]" aria-hidden>
          {[1, 0, 1, 0, 1, 1, 1, 0, 1].map((on, i) => <span key={i} className={cn("size-[4px]", on ? "bg-ink" : "")} />)}
        </span>
        <span className="text-[15px] font-bold tracking-[-0.02em]">Copilot</span>
        <span className="ml-auto flex items-center gap-1.5 font-mono text-[11px] text-muted-foreground">
          <span className={cn("size-1.5", working ? "pulse-dot bg-cab" : "bg-positive")} />
          {working ? "Working…" : "Mistral Large 4"}
        </span>
        {onToggle && (
          <button onClick={onToggle} aria-label="Collapse the copilot" title="Collapse to give the workspace more room"
            className="-mr-1 flex size-8 items-center justify-center text-ink/60 transition-[background-color,color,transform] duration-150 hover:bg-cab/20 hover:text-ink active:scale-95">
            <PanelLeftClose className="size-4" />
          </button>
        )}
      </header>

      <div ref={scroller} className="relative min-h-0 flex-1 overflow-y-auto">
        {!started ? <EmptyState onAsk={ask} /> : (
          <div className="flex flex-col gap-5 px-4 py-5">
            <div className="rise-in">
              <div className="dv-kicker text-[10px] text-muted-foreground">You asked</div>
              <p className="mt-1 border-l-[3px] border-cab pl-3 text-[17px] leading-snug font-semibold tracking-[-0.01em]">{view.question}</p>
            </div>
            <Progress view={view} />
            <Outcome view={view} />
          </div>
        )}
      </div>

      <Composer disabled={working} onAsk={ask} asOf={asOf} setAsOf={setAsOf}
        fleet={fleet} setFleet={setFleet} model={model} setModel={setModel} />
    </section>
  );
}

/* ------------------------------------------------------------------ empty */

function EmptyState({ onAsk }: { onAsk: (q: string) => void }) {
  return (
    <div className="flex flex-col gap-6 px-4 py-5">
      <div>
        <h2 className="text-heading">What should the fleet prepare for?</h2>
        <p className="mt-1.5 text-body-sm text-muted-foreground">
          Ask in plain words. The copilot forecasts tomorrow's demand for every zone, checks how much to trust it,
          and proposes where to send idle vehicles. Nothing moves until you approve.
        </p>
      </div>
      <div>
        <div className="dv-kicker mb-2 text-[10px] text-muted-foreground">Try</div>
        <ul className="border-t border-ink/10">
          {SUGGESTIONS.map((q) => (
            <li key={q} className="border-b border-ink/10">
              <button onClick={() => onAsk(q)}
                className="group flex w-full items-center gap-3 py-3 text-left text-body-sm font-medium transition-colors duration-150 hover:bg-cab/15 active:scale-[0.99]">
                <span className="flex-1 pl-1">{q}</span>
                <ArrowRight className="mr-1 size-4 text-ink/30 transition-transform duration-150 ease-[var(--ease-out)] group-hover:translate-x-0.5 group-hover:text-ink" />
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ progress */

function Progress({ view }: { view: MissionView }) {
  const working = busy(view);
  const by = new Map<number, AgentEvent>(view.events.filter((e) => e.step < 99).map((e) => [e.step, e]));
  const done = [...by.values()].filter((e) => e.status !== "running");
  const sql = done.reduce((n, e) => n + (e.detail?.sql?.length ?? 0), 0);
  const [open, setOpen] = useState(true);
  useEffect(() => { setOpen(working); }, [working]);
  const current = working ? STEPS.find((s) => !by.has(s.step) || by.get(s.step)!.status === "running") : undefined;

  return (
    <Collapsible open={open} onOpenChange={setOpen}>
      <CollapsibleTrigger className="group flex w-full items-center gap-2 text-left">
        <span className="dv-kicker text-[10px] text-muted-foreground">Copilot</span>
        <span className="text-label font-semibold">
          {working ? (current ? `${current.label}…` : "Starting…") : `Worked through ${done.length} steps`}
        </span>
        <span className="ml-auto font-mono text-[11px] text-muted-foreground">
          {!working && `${sql} queries${view.latency_s != null ? ` · ${Math.round(view.latency_s)} s` : ""}`}
        </span>
        <ChevronRight className="size-3.5 text-muted-foreground transition-transform duration-200 ease-[var(--ease-out)] group-data-[state=open]:rotate-90" />
      </CollapsibleTrigger>
      <CollapsibleContent>
        <ol className="mt-3 flex flex-col">
          {STEPS.map((s, i) => <Step key={s.step} meta={s} e={by.get(s.step)} active={current?.step === s.step} last={i === STEPS.length - 1} />)}
        </ol>
      </CollapsibleContent>
    </Collapsible>
  );
}

function Step({ meta, e, active, last }: { meta: (typeof STEPS)[number]; e?: AgentEvent; active: boolean; last: boolean }) {
  const status = e?.status === "running" || (!e && active) ? "running" : e?.status ?? "pending";
  const d = e?.detail ?? {};
  const finished = status !== "running" && status !== "pending";
  const warn = status === "warning" || status === "awaiting_approval";
  const bad = status === "failed" || status === "stopped";

  const marker = (
    <span className={cn("relative z-10 flex size-5 flex-none items-center justify-center text-[10px] font-black",
      status === "pending" && "border border-ink/20 bg-paper text-ink/30",
      status === "running" && "bg-cab text-ink",
      finished && !warn && !bad && "bg-ink text-white",
      warn && "bg-cab text-ink", bad && "bg-negative text-white")}>
      {status === "running" ? <Loader2 className="size-3 animate-spin" />
        : warn ? "!" : bad ? "×" : finished ? <Check className="size-3" strokeWidth={3} /> : meta.step}
    </span>
  );

  const head = (
    <span className="flex min-w-0 flex-1 items-baseline gap-2">
      <span className={cn("truncate text-body-sm font-semibold", status === "pending" && "text-ink/35")}>{meta.label}</span>
      {warn && <span className="font-mono text-[10px] font-medium text-[#9a7000] uppercase">{status === "awaiting_approval" ? "needs you" : "flagged"}</span>}
      <span className="ml-auto flex-none font-mono text-[11px] text-muted-foreground">{finished && d.latency_s != null ? `${d.latency_s}s` : ""}</span>
    </span>
  );

  return (
    <li className="relative flex gap-3 pb-3">
      {!last && <span className="absolute top-5 bottom-0 left-[9.5px] w-px bg-ink/10" aria-hidden />}
      {marker}
      {finished ? (
        <Collapsible className="min-w-0 flex-1">
          <CollapsibleTrigger className="group flex w-full items-baseline gap-1 text-left">
            {head}
            <ChevronRight className="size-3 flex-none translate-y-0.5 text-ink/30 transition-transform duration-200 ease-[var(--ease-out)] group-data-[state=open]:rotate-90" />
          </CollapsibleTrigger>
          <p className="mt-0.5 line-clamp-2 text-[13px] leading-snug text-muted-foreground">{e!.summary}</p>
          <CollapsibleContent>
            <StepDetail d={d} who={meta.who} />
          </CollapsibleContent>
        </Collapsible>
      ) : (
        <div className="min-w-0 flex-1">{head}<p className="mt-0.5 font-mono text-[11px] text-ink/35">{meta.who}</p></div>
      )}
    </li>
  );
}

function StepDetail({ d, who }: { d: any; who: string }) {
  return (
    <div className="mt-2 flex flex-col gap-2 border-l border-ink/10 pl-3">
      <div className="font-mono text-[11px] text-muted-foreground">
        {who}
        {d.llm === "mistral" && ` · ${num(d.tokens)} tokens`}
        {d.cost_usd > 0 && ` · $${d.cost_usd.toFixed(4)}`}
        {d.llm === "fallback" && <span className="text-negative"> · rule-based fallback</span>}
      </div>
      {d.reasoning && (
        <Collapsible>
          <CollapsibleTrigger className="group flex items-center gap-1 text-[12px] font-medium text-ink/70 hover:text-ink">
            <ChevronRight className="size-3 transition-transform duration-200 ease-[var(--ease-out)] group-data-[state=open]:rotate-90" />
            Model reasoning · {Math.max(1, Math.round(d.thought_s ?? 0))} s
          </CollapsibleTrigger>
          <CollapsibleContent>
            <p className="mt-1.5 max-h-52 overflow-y-auto text-[12px] leading-relaxed whitespace-pre-wrap text-muted-foreground">{d.reasoning}</p>
          </CollapsibleContent>
        </Collapsible>
      )}
      {d.spec && <Code label="Forecast request (function call)">{JSON.stringify(d.spec, null, 2)}</Code>}
      {d.sql?.map((q: string, i: number) => <Code key={i} label={`ClickHouse query ${i + 1}`}>{q}</Code>)}
      {d.rows_read > 0 && <div className="font-mono text-[11px] text-muted-foreground">{num(d.rows_read)} rows returned</div>}
    </div>
  );
}

function Code({ label, children }: { label: string; children: string }) {
  return (
    <div>
      <div className="mb-1 font-mono text-[10px] tracking-[0.06em] text-muted-foreground uppercase">{label}</div>
      <pre className="max-h-44 overflow-auto border border-ink/10 bg-ground p-2.5 font-mono text-[11px] leading-relaxed whitespace-pre-wrap text-ink/80">{children}</pre>
    </div>
  );
}

/* ------------------------------------------------------------------ outcome */

function Outcome({ view }: { view: MissionView }) {
  const terminal = view.events.find((e) => e.step === 99);
  if (terminal && !view.decision) {
    return (
      <div className="rise-in flex gap-2.5 border-2 border-negative p-3 text-body-sm">
        <AlertTriangle className="mt-0.5 size-4 flex-none text-negative" />
        <div><div className="font-semibold">{terminal.status === "failed" ? "Something went wrong" : "Stopped before recommending"}</div>
          <p className="mt-0.5 text-muted-foreground">{terminal.summary}</p></div>
      </div>
    );
  }
  if (!view.decision) return null;

  const d = view.decision;
  const plan = d.chosen === "q90" ? d.q90_plan : d.q50_plan;
  const first = [...plan.actions].sort((a: any, b: any) => String(a.window_start).localeCompare(String(b.window_start)))[0];
  const ev = view.evaluation;
  const escalated = view.gate && view.gate.route !== "proceed";

  return (
    <article data-answer className="rise-in border-2 border-ink">
      <div className="flex items-center gap-2 bg-ink px-3 py-1.5 text-white">
        <span className="dv-kicker text-[10px]">Recommendation</span>
        <span className="ml-auto font-mono text-[10px] text-cab uppercase">approval required</span>
      </div>
      <dl className="grid grid-cols-3 border-b border-ink/10">
        <Stat label="Vehicles" value={num(plan.vehicles)} />
        <Stat label="Zones" value={num(plan.actions.length)} />
        <Stat label="First move" value={first ? hh(String(first.window_start)) : "–"} sub={first ? day(String(first.window_start)) : ""} />
      </dl>
      <div className="flex flex-col gap-3 p-3">
        <p className="text-body-sm leading-relaxed">{d.operator_message}</p>
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge variant="ink">Planned on {d.chosen.toUpperCase()}</Badge>
          {ev && <Badge variant={ev.risk_level === "low" ? "positive" : ev.risk_level === "high" ? "negative" : "cab"}>Forecast risk {ev.risk_level}</Badge>}
          {escalated && <Badge variant="neutral">Flagged for review</Badge>}
        </div>
        <Collapsible>
          <CollapsibleTrigger className="group flex items-center gap-1 text-label font-semibold">
            <ChevronRight className="size-3.5 transition-transform duration-200 ease-[var(--ease-out)] group-data-[state=open]:rotate-90" />
            Why this plan
          </CollapsibleTrigger>
          <CollapsibleContent>
            <div className="mt-2 flex flex-col gap-2 text-[13px] leading-relaxed text-ink/75">
              <p>{d.rationale}</p>
              {ev?.narrative && <p><span className="font-semibold text-ink">Reliability. </span>{ev.narrative}</p>}
              <p className="font-mono text-[11px] text-muted-foreground">Fleet supply is simulated: the data has pickups, not vehicles.</p>
            </div>
          </CollapsibleContent>
        </Collapsible>
        <div className="flex flex-wrap gap-2 pt-1">
          <Button asChild variant="cab" size="sm"><a href="#decision">Review & approve <ArrowRight /></a></Button>
          <Button asChild variant="glass" size="sm"><a href="#forecast">See forecast</a></Button>
          <Button asChild variant="glass" size="sm"><a href="#trust">Can I trust it?</a></Button>
        </div>
      </div>
      {view.trace_url && (
        <a href={view.trace_url} target="_blank" rel="noreferrer"
          className="flex items-center gap-1.5 border-t border-ink/10 px-3 py-2 font-mono text-[11px] text-muted-foreground transition-colors duration-150 hover:bg-cab/15 hover:text-ink">
          Full trace in Langfuse <ExternalLink className="size-3" />
          <span className="ml-auto">{view.latency_s != null && `${view.latency_s}s`}{view.cost_usd != null && ` · $${view.cost_usd.toFixed(4)}`}</span>
        </a>
      )}
    </article>
  );
}

function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="border-r border-ink/10 px-3 py-2.5 last:border-r-0">
      <dt className="font-mono text-[10px] tracking-[0.06em] text-muted-foreground uppercase">{label}</dt>
      <dd className="dv-number mt-0.5 text-[24px] leading-none">{value}</dd>
      {sub && <dd className="mt-1 font-mono text-[10px] text-muted-foreground">{sub}</dd>}
    </div>
  );
}

/* ------------------------------------------------------------------ composer */

function Composer({ disabled, onAsk, asOf, setAsOf, fleet, setFleet, model, setModel }: {
  disabled: boolean; onAsk: (q: string) => void; asOf: string; setAsOf: (s: string) => void;
  fleet: number; setFleet: (n: number) => void; model: string; setModel: (m: string) => void;
}) {
  const [q, setQ] = useState("");
  const send = () => { if (!disabled && q.trim().length > 2) { onAsk(q.trim()); setQ(""); } };
  return (
    <div className="flex-none border-t border-ink/10 p-3">
      <div className="flex items-end border border-ink/20 bg-paper transition-colors duration-150 focus-within:border-ink">
        <Textarea rows={1} value={q} disabled={disabled} onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
          placeholder={disabled ? "The copilot is working…" : "Ask about tomorrow's demand"} className="max-h-32" />
        <Button size="icon" className="m-1 size-9 flex-none" onClick={send} disabled={disabled || q.trim().length < 3} aria-label="Send">
          {disabled ? <Loader2 className="animate-spin" /> : <ArrowUp />}
        </Button>
      </div>
      <div className="mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-2">
        <Field label="Scenario">
          <Select value={asOf} onValueChange={setAsOf} disabled={disabled}>
            <SelectTrigger aria-label="Scenario date"><SelectValue /></SelectTrigger>
            <SelectContent>
              {SCENARIOS.map((s) => (
                <SelectItem key={s.as_of} value={s.as_of}>{s.label} <span className="text-muted-foreground">· {s.note}</span></SelectItem>
              ))}
            </SelectContent>
          </Select>
        </Field>
        <Field label="Idle vehicles">
          <input type="number" min={0} max={2000} step={10} value={fleet} disabled={disabled} aria-label="Idle vehicles"
            onChange={(e) => setFleet(Math.max(0, +e.target.value))}
            className="h-8 w-16 border border-ink/15 bg-paper px-2 font-mono text-[12px] outline-none focus:border-ink" />
        </Field>
        <Field label="Model">
          <div className="flex" role="radiogroup" aria-label="Timestral model">
            {["28M", "209M"].map((m) => (
              <button key={m} role="radio" aria-checked={model === m} onClick={() => setModel(m)} disabled={disabled}
                className={cn("-ml-px h-8 border px-2.5 font-mono text-[11px] transition-colors duration-150 first:ml-0",
                  model === m ? "relative border-ink bg-ink text-white" : "border-ink/15 hover:border-ink/40")}>{m}</button>
            ))}
          </div>
        </Field>
      </div>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center gap-1.5">
      <span className="font-mono text-[10px] tracking-[0.04em] text-muted-foreground uppercase">{label}</span>
      {children}
    </div>
  );
}
