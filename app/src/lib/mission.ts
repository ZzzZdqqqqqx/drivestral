import { useCallback, useEffect, useRef, useState } from "react";
import { API, get, post } from "./api";

export type AgentEvent = {
  step: number;
  agent: string;
  status: "running" | "completed" | "warning" | "stopped" | "failed" | "awaiting_approval";
  summary: string;
  detail: any;
  at: string;
};

export type ZoneForecast = {
  zone_id: string; zone_name: string; ts: string[];
  q10: number[]; q50: number[]; q90: number[]; naive: number[]; history: number[];
};

/** Everything the journey renders, filled progressively from the SSE stream. */
export type MissionView = {
  mission_id?: string;
  trace_id?: string;
  trace_url?: string | null;
  question?: string;
  as_of?: string;
  status: string;
  events: AgentEvent[];
  spec?: any;
  data?: { zones: any[]; notes: string[]; citywide?: any };
  forecast?: { model: string; spec_hash: string; cached: boolean; zones: ZoneForecast[]; runtime_s: number };
  evaluation?: any;
  gate?: any;
  decision?: any;
  actions?: any[];
  outcome?: any;
  stop_reason?: string;
  error?: string;
  cost_usd?: number;
  latency_s?: number;
};

export type MissionInput = { question: string; as_of: string; fleet_available: number; model_size: string };

const EMPTY: MissionView = { status: "idle", events: [] };

function fold(view: MissionView, e: AgentEvent): MissionView {
  const events = [...view.events.filter((x) => !(x.step === e.step && x.status === "running")), e];
  const v: MissionView = { ...view, events };
  const d = e.detail || {};
  if (d.spec) v.spec = d.spec;
  if (d.zones && d.notes) v.data = { zones: d.zones, notes: d.notes, citywide: d.citywide };
  if (d.forecast) v.forecast = d.forecast;
  if (d.evaluation) v.evaluation = d.evaluation;
  if (d.gate) v.gate = d.gate;
  if (d.decision) v.decision = d.decision;
  return v;
}

function fromSnapshot(s: any): MissionView {
  const r = s.result || {};
  const latest = new Map<number, AgentEvent>();
  for (const e of s.events as AgentEvent[]) {
    const prev = latest.get(e.step);
    if (!prev || prev.status === "running") latest.set(e.step, e);
  }
  return {
    mission_id: s.mission_id, trace_id: s.trace_id, trace_url: s.trace_url, question: s.question,
    as_of: s.as_of, status: s.status, events: [...latest.values()].sort((a, b) => a.step - b.step),
    spec: r.spec, data: r.data, forecast: r.forecast, evaluation: r.evaluation, gate: r.gate,
    decision: r.decision, actions: r.actions, outcome: r.outcome, stop_reason: r.stop_reason,
    error: r.error, cost_usd: r.cost_usd ?? s.cost_usd, latency_s: r.latency_s,
  };
}

export function useMission() {
  const [view, setView] = useState<MissionView>(EMPTY);
  const es = useRef<EventSource | null>(null);

  const listen = useCallback((id: string) => {
    es.current?.close();
    const src = new EventSource(`${API}/api/missions/${id}/events`);
    es.current = src;
    src.addEventListener("agent", (m: MessageEvent) => setView((v) => fold(v, JSON.parse(m.data))));
    src.addEventListener("done", (m: MessageEvent) => { setView(fromSnapshot(JSON.parse(m.data))); src.close(); });
    src.onerror = () => {
      src.close();
      get(`/api/missions/${id}`).then((s) => s.events && setView(fromSnapshot(s))).catch(() => {});
    };
  }, []);

  const start = useCallback(async (input: MissionInput) => {
    setView({ ...EMPTY, status: "starting", question: input.question });
    try {
      const s = await post("/api/missions", input);
      setView({ ...EMPTY, status: "running", mission_id: s.mission_id, trace_id: s.trace_id,
                trace_url: s.trace_url, question: s.question, as_of: s.as_of });
      history.replaceState(null, "", `?id=${s.mission_id}`);
      listen(s.mission_id);
    } catch (err: any) {
      setView({ ...EMPTY, status: "failed", error: String(err.message || err), question: input.question });
    }
  }, [listen]);

  const reset = useCallback(() => {
    es.current?.close();
    history.replaceState(null, "", location.pathname);
    setView(EMPTY);
  }, []);

  useEffect(() => {
    const id = new URLSearchParams(location.search).get("id");
    if (id) get(`/api/missions/${id}`).then((s) => {
      if (!s.events) return;
      setView(fromSnapshot(s));
      if (s.status === "running") listen(id);
    }).catch(() => {});
    return () => es.current?.close();
  }, [listen]);

  return { view, start, reset, setView };
}

export const busy = (v: MissionView) => v.status === "running" || v.status === "starting";
