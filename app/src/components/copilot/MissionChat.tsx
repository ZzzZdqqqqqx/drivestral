import { useEffect, useRef, useState } from "react";
import {
  ArrowUp, Brain, ChevronDown, Database, ExternalLink, GitBranch, LineChart, Loader2, Route, ShieldCheck, Sparkles, Truck,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { num } from "@/lib/api";
import { busy, type AgentEvent, type MissionInput, type MissionView } from "@/lib/mission";

/* Tool name → friendly label + icon (Foliofox's label map, applied to our agents). */
const TOOLS: Record<number, { label: string; agent: string; icon: any }> = {
  1: { label: "Planning the mission", agent: "Orchestrator · Mistral Large 4", icon: Route },
  2: { label: "Querying demand history", agent: "Data Agent · ClickHouse", icon: Database },
  3: { label: "Forecasting the next 24 h", agent: "Forecast Agent · Timestral", icon: LineChart },
  4: { label: "Checking forecast reliability", agent: "Evaluation Agent", icon: ShieldCheck },
  5: { label: "Deciding whether to proceed", agent: "Orchestrator gate", icon: GitBranch },
  6: { label: "Drafting the repositioning plan", agent: "Decision Agent", icon: Truck },
};

const BADGE: Record<string, { text: string; cls: string }> = {
  running: { text: "Running", cls: "bg-panel-line text-[#d6d6d6]" },
  completed: { text: "Done", cls: "bg-positive/20 text-[#7ee2a8]" },
  warning: { text: "Warning", cls: "bg-cab/20 text-cab" },
  awaiting_approval: { text: "Needs approval", cls: "bg-cab text-ink" },
  stopped: { text: "Stopped", cls: "bg-negative/25 text-[#ffb4b4]" },
  failed: { text: "Error", cls: "bg-negative/25 text-[#ffb4b4]" },
};

const PRESETS = [
  { label: "Sat 27 Jun", as_of: "2015-06-27T00:00:00Z" },
  { label: "Thu 18 Jun", as_of: "2015-06-18T00:00:00Z" },
  { label: "Fri 19 Jun", as_of: "2015-06-19T00:00:00Z" },
];

export const SUGGESTIONS = [
  "Prepare Manhattan for tomorrow's demand.",
  "Which zones will be underserved or spike tomorrow?",
  "Should we reposition taxis to JFK and LaGuardia tomorrow?",
];

export default function MissionChat({ view, onAsk, asOf, setAsOf, className }: {
  view: MissionView; onAsk: (i: MissionInput) => void; asOf: string; setAsOf: (s: string) => void; className?: string;
}) {
  const scroller = useRef<HTMLDivElement>(null);
  useEffect(() => { scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" }); },
    [view.events.length, view.decision, view.status]);
  const started = view.status !== "idle";

  return (
    <div className={cn("dv-panel flex min-h-0 flex-col overflow-hidden", className)}>
      <div className="flex items-center justify-between gap-2 border-b border-panel-line px-5 py-3.5">
        <div className="flex items-center gap-2.5">
          <span className="flex size-7 items-center justify-center rounded-[8px] bg-cab text-ink"><Sparkles className="size-4" /></span>
          <span className="text-[15px] font-bold">Fleet copilot</span>
        </div>
        <span className="rounded-full bg-panel-row px-3 py-1 font-mono text-[11px] text-panel-muted">Mistral Large 4 · orchestrator</span>
      </div>

      <div ref={scroller} className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto px-5 py-5">
        {!started ? (
          <div className="flex flex-col gap-3">
            <p className="text-[15px] leading-relaxed text-[#d6d6d6]">Ask about tomorrow. I plan the work, query ClickHouse, forecast every zone with Timestral, check how reliable it is, then propose where to send vehicles. Nothing ships until you approve.</p>
            <div className="flex flex-col gap-2">
              {SUGGESTIONS.map((q) => (
                <button key={q} onClick={() => onAsk({ question: q, as_of: asOf, fleet_available: 300, model_size: "28M" })}
                  className="rounded-[14px] border border-panel-line bg-panel-row px-4 py-3 text-left text-[14px] text-white transition-colors hover:border-cab">
                  {q}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <>
            <div className="rise-in ml-auto max-w-[88%] rounded-[18px] rounded-br-[4px] bg-cab px-4 py-3 text-[15px] font-semibold text-ink">{view.question}</div>
            <AssistantTurn view={view} />
          </>
        )}
      </div>

      <ChatInput disabled={busy(view)} onAsk={onAsk} asOf={asOf} setAsOf={setAsOf} />
    </div>
  );
}

function AssistantTurn({ view }: { view: MissionView }) {
  const steps = view.events.filter((e) => e.step < 99).sort((a, b) => a.step - b.step);
  const live = busy(view);
  const plan = steps.find((e) => e.step === 1);
  const terminal = view.events.find((e) => e.step === 99);
  const sources = steps.reduce((n, e) => n + (e.detail?.sql?.length ?? 0), 0) + (steps.some((e) => e.step === 3 && e.status !== "running") ? 2 : 0);
  const [open, setOpen] = useState(true);
  useEffect(() => { if (!live) setOpen(false); }, [live]);
  const nextStep = live ? (steps.length ? Math.max(...steps.map((s) => s.step)) + (steps.every((s) => s.status !== "running") ? 1 : 0) : 1) : null;

  return (
    <div className="flex flex-col gap-3">
      {plan?.detail?.reasoning ? <Thought seconds={plan.detail.thought_s} text={plan.detail.reasoning} />
        : live && !plan && <div className="flex items-center gap-2 text-[13px] text-panel-muted"><Brain className="pulse-dot size-4" />Thinking…</div>}

      {steps.length > 0 && (
        <div className="rounded-[16px] border border-panel-line bg-panel-row/60">
          <button onClick={() => setOpen(!open)} className="flex w-full items-center gap-2 px-4 py-3 text-left text-[13px] font-semibold text-[#e6e6e6]">
            {live ? <Loader2 className="size-4 animate-spin text-cab" /> : <Database className="size-4 text-cab" />}
            <span>{live ? "Analysing" : "Analysed"} {sources} data source{sources === 1 ? "" : "s"} · {steps.filter((s) => s.status !== "running").length} steps</span>
            <ChevronDown className={cn("ml-auto size-4 text-panel-muted transition-transform", open && "rotate-180")} />
          </button>
          {open && (
            <ul className="flex flex-col gap-1 px-2 pb-2">
              {steps.map((e) => <ToolRow key={e.step} e={e} />)}
              {nextStep && nextStep <= 6 && !steps.some((s) => s.step === nextStep) && !terminal && (
                <ToolRow e={{ step: nextStep, agent: "", status: "running", summary: "", detail: {}, at: "" }} />
              )}
            </ul>
          )}
        </div>
      )}

      {terminal && <p className={cn("rounded-[14px] px-4 py-3 text-[14px]", terminal.status === "failed" ? "bg-negative/20 text-[#ffb4b4]" : "bg-cab/15 text-cab")}>{terminal.summary}</p>}

      {view.decision && <Answer view={view} />}
    </div>
  );
}

function ToolRow({ e }: { e: AgentEvent }) {
  const t = TOOLS[e.step] ?? { label: e.agent, agent: e.agent, icon: Database };
  const [open, setOpen] = useState(false);
  const Icon = t.icon;
  const b = BADGE[e.status] ?? BADGE.completed;
  const d = e.detail || {};
  const expandable = e.status !== "running";
  return (
    <li className="rise-in rounded-[12px] hover:bg-panel-row">
      <button disabled={!expandable} onClick={() => setOpen(!open)} className="flex w-full items-center gap-3 px-2.5 py-2 text-left">
        <span className="flex size-8 flex-none items-center justify-center rounded-[9px] bg-panel-line">
          {e.status === "running" ? <Loader2 className="size-4 animate-spin text-cab" /> : <Icon className="size-4 text-cab" />}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-[14px] font-semibold text-white">{t.label}</span>
          <span className="block truncate font-mono text-[11px] text-panel-muted">{t.agent}{d.latency_s != null && ` · ${d.latency_s}s`}{d.cost_usd > 0 && ` · $${d.cost_usd.toFixed(4)}`}</span>
        </span>
        <span className={cn("rounded-full px-2.5 py-0.5 text-[11px] font-semibold", b.cls)}>{b.text}</span>
        {expandable && <ChevronDown className={cn("size-3.5 flex-none text-panel-muted transition-transform", open && "rotate-180")} />}
      </button>
      {open && (
        <div className="rise-in flex flex-col gap-2 px-3 pb-3 pl-[52px]">
          <p className="text-[13px] leading-snug text-[#e6e6e6]">{e.summary}</p>
          {d.reasoning && <Thought seconds={d.thought_s} text={d.reasoning} small />}
          {d.llm && <div className="font-mono text-[11px] text-panel-muted">LLM: {d.llm === "mistral" ? `${d.model} · ${num(d.tokens)} tokens` : `rule-based fallback (${d.llm_error ?? "no key"})`}</div>}
          {d.spec && <Code label="ForecastSpec (tool call)">{JSON.stringify(d.spec, null, 2)}</Code>}
          {d.sql?.map((q: string, i: number) => <Code key={i} label={`SQL ${i + 1} · ClickHouse`}>{q}</Code>)}
          {d.rows_read > 0 && <div className="font-mono text-[11px] text-panel-muted">{num(d.rows_read)} rows returned</div>}
          {d.forecast && <div className="font-mono text-[11px] text-panel-muted">{d.forecast.model} · spec_hash {d.forecast.spec_hash}{d.forecast.cached ? " · cache hit" : ` · ${d.forecast.runtime_s}s on CPU`}</div>}
        </div>
      )}
    </li>
  );
}

function Thought({ seconds, text, small }: { seconds?: number; text: string; small?: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <div>
      <button onClick={() => setOpen(!open)} className={cn("flex items-center gap-1.5 text-panel-muted hover:text-white", small ? "text-[12px]" : "text-[13px]")}>
        <Brain className="size-3.5" />Thought for {seconds != null ? `${Math.max(1, Math.round(seconds))} s` : "a moment"}
        <ChevronDown className={cn("size-3.5 transition-transform", open && "rotate-180")} />
      </button>
      {open && <p className="rise-in mt-2 max-h-60 overflow-y-auto border-l-2 border-panel-line pl-3 text-[12.5px] leading-relaxed whitespace-pre-wrap text-panel-muted">{text}</p>}
    </div>
  );
}

function Answer({ view }: { view: MissionView }) {
  const d = view.decision;
  const ev = view.evaluation;
  const nActions = view.actions?.length ?? (d.chosen === "q90" ? d.q90_plan : d.q50_plan).actions.length;
  return (
    <div className="rise-in flex flex-col gap-3">
      <p className="text-[16px] leading-relaxed font-semibold text-white">{d.operator_message}</p>
      <p className="text-[14px] leading-relaxed text-[#cfcfcf]">{d.rationale}</p>
      {ev && <p className="text-[13px] leading-relaxed text-panel-muted"><span className={cn("mr-1.5 font-semibold", ev.risk_level === "low" ? "text-[#7ee2a8]" : ev.risk_level === "high" ? "text-[#ffb4b4]" : "text-cab")}>Forecast risk {ev.risk_level}.</span>{ev.narrative}</p>}
      <div className="flex flex-wrap gap-2">
        <a href="#approve" className="rounded-full bg-cab px-3.5 py-1.5 text-[13px] font-semibold text-ink hover:bg-white">Review {nActions} actions</a>
        <a href="#identify" className="rounded-full border border-panel-line px-3.5 py-1.5 text-[13px] text-white hover:border-cab">Zones & ranges</a>
        <a href="#measure" className="rounded-full border border-panel-line px-3.5 py-1.5 text-[13px] text-white hover:border-cab">Trust & baseline</a>
        {view.trace_url && <a href={view.trace_url} target="_blank" rel="noreferrer" className="flex items-center gap-1 rounded-full border border-panel-line px-3.5 py-1.5 text-[13px] text-cab hover:border-cab">Langfuse trace <ExternalLink className="size-3" /></a>}
      </div>
      {view.cost_usd != null && view.latency_s != null && (
        <div className="font-mono text-[11px] text-panel-muted">trace {view.trace_id?.slice(0, 10)} · {view.latency_s}s · ${view.cost_usd.toFixed(4)} LLM cost</div>
      )}
    </div>
  );
}

function Code({ label, children }: { label: string; children: string }) {
  return (
    <div>
      <div className="mb-1 font-mono text-[10px] tracking-[0.06em] text-panel-muted uppercase">{label}</div>
      <pre className="max-h-48 overflow-auto rounded-[10px] bg-dark p-3 font-mono text-[11px] leading-relaxed whitespace-pre-wrap text-[#cfcfcf]">{children}</pre>
    </div>
  );
}

function ChatInput({ disabled, onAsk, asOf, setAsOf }: { disabled: boolean; onAsk: (i: MissionInput) => void; asOf: string; setAsOf: (s: string) => void }) {
  const [q, setQ] = useState("");
  const [fleet, setFleet] = useState(300);
  const [model, setModel] = useState("28M");
  const send = () => { if (q.trim().length > 2 && !disabled) { onAsk({ question: q.trim(), as_of: asOf, fleet_available: fleet, model_size: model }); setQ(""); } };
  return (
    <div className="border-t border-panel-line p-3">
      <div className="flex items-end gap-2 rounded-[18px] border border-panel-line bg-panel-row p-2 focus-within:border-cab">
        <textarea rows={1} value={q} disabled={disabled} onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
          placeholder={disabled ? "Agents at work…" : "Ask about tomorrow's demand…"}
          className="max-h-32 min-h-9 flex-1 resize-none bg-transparent px-2 py-1.5 text-[15px] text-white outline-none placeholder:text-panel-muted" />
        <button onClick={send} disabled={disabled || q.trim().length < 3} aria-label="Send"
          className="flex size-9 items-center justify-center rounded-[12px] bg-cab text-ink transition-transform active:scale-95 disabled:opacity-30">
          {disabled ? <Loader2 className="size-4 animate-spin" /> : <ArrowUp className="size-4" />}
        </button>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-1.5 px-1 font-mono text-[11px] text-panel-muted">
        <span>now =</span>
        {PRESETS.map((p) => (
          <button key={p.as_of} onClick={() => setAsOf(p.as_of)} disabled={disabled}
            className={cn("rounded-full px-2 py-0.5", asOf === p.as_of ? "bg-white text-ink" : "hover:text-white")}>{p.label}</button>
        ))}
        <span className="ml-2">fleet</span>
        <input type="number" min={0} max={2000} step={10} value={fleet} onChange={(e) => setFleet(+e.target.value)}
          className="w-14 rounded-[6px] bg-panel-row px-1.5 py-0.5 text-white outline-none" />
        <span className="ml-2">Timestral</span>
        {["28M", "209M"].map((m) => (
          <button key={m} onClick={() => setModel(m)} className={cn("rounded-full px-2 py-0.5", model === m ? "bg-white text-ink" : "hover:text-white")}>{m}</button>
        ))}
      </div>
    </div>
  );
}
