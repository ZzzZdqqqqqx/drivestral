import { useEffect, useState } from "react";
import { Check, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { get, hh, num, post } from "@/lib/api";

const STATUS: Record<string, "positive" | "cab" | "negative" | "neutral"> = {
  awaiting_approval: "cab", escalated: "cab", pending_approval: "cab", approved: "positive",
  completed: "positive", rejected: "negative", stopped: "negative", failed: "negative", running: "neutral",
};

export default function History() {
  const [missions, setMissions] = useState<any[]>([]);
  const [actions, setActions] = useState<any[]>([]);
  const [filter, setFilter] = useState("pending_approval");
  const load = () => {
    get("/api/missions").then(setMissions).catch(() => {});
    get(`/api/approvals?status=${filter}`).then(setActions).catch(() => {});
  };
  useEffect(load, [filter]);

  async function decide(id: string, approve: boolean) {
    await post(`/api/approvals/${id}`, { approve, operator: "fleet-operator" });
    load();
  }

  return (
    <div className="grid items-start gap-8 xl:grid-cols-[1fr_1fr]">
      <section>
        <div className="dv-kicker text-muted-foreground">ClickHouse · missions</div>
        <h1 className="mt-1 mb-4 text-title">Past missions</h1>
        <ul className="flex flex-col gap-px border border-ink/10 bg-ink/10">
          {missions.map((m, i) => (
            <li key={m.mission_id} className="rise-in bg-paper" style={{ ["--i" as any]: Math.min(i, 10) }}>
              <a href={`/?id=${m.mission_id}`} className="block p-4 hover:bg-cab/10">
                <div className="flex items-center gap-2">
                  <Badge variant={STATUS[m.status] ?? "neutral"}>{m.status.replace("_", " ")}</Badge>
                  <span className="font-mono text-[11px] text-muted-foreground">{String(m.created_at).slice(0, 19).replace("T", " ")} · as_of {String(m.as_of).slice(0, 10)} · ${Number(m.cost_usd).toFixed(4)} · {Number(m.latency_s).toFixed(1)}s</span>
                </div>
                <div className="mt-1.5 font-semibold">{m.question}</div>
                {m.summary && <div className="mt-1 line-clamp-2 text-label text-muted-foreground">{m.summary}</div>}
              </a>
            </li>
          ))}
          {!missions.length && <li className="bg-paper p-4 text-label text-muted-foreground">No mission yet.</li>}
        </ul>
      </section>

      <section>
        <div className="dv-kicker text-muted-foreground">Sandbox · proposed_actions</div>
        <div className="mt-1 mb-4 flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-title">Approval queue</h2>
          <div className="flex">
            {[["pending_approval", "Pending"], ["approved", "Approved"], ["rejected", "Rejected"], ["", "All"]].map(([k, l]) => (
              <button key={k} onClick={() => setFilter(k)}
                className={cn("h-8 border px-3 text-label -ml-px", filter === k ? "border-ink bg-ink text-white" : "border-ink/15 bg-paper")}>{l}</button>
            ))}
          </div>
        </div>
        <ul className="flex flex-col gap-px border border-ink/10 bg-ink/10">
          {actions.map((a) => (
            <li key={a.action_id} className="flex flex-wrap items-center gap-3 bg-paper p-3">
              <span className="dv-number flex size-11 flex-none items-center justify-center bg-ink text-white">{a.vehicles}</span>
              <div className="min-w-0 flex-1">
                <div className="font-semibold">{a.zone_name}</div>
                <div className="font-mono text-[11px] text-muted-foreground">{String(a.window_start).slice(5, 10)} {hh(String(a.window_start))}→{hh(String(a.window_end))} · Q50 {num(a.q50)} / Q90 {num(a.q90)} · {String(a.basis).toUpperCase()} · <a className="underline" href={`/?id=${a.mission_id}`}>mission</a></div>
              </div>
              {a.status === "pending_approval" ? (
                <div className="flex gap-2">
                  <Button size="sm" variant="approve" onClick={() => decide(a.action_id, true)}><Check />Approve</Button>
                  <Button size="sm" variant="reject" onClick={() => decide(a.action_id, false)}><X /></Button>
                </div>
              ) : <Badge variant={STATUS[a.status]}>{a.status}</Badge>}
            </li>
          ))}
          {!actions.length && <li className="bg-paper p-4 text-label text-muted-foreground">Nothing here.</li>}
        </ul>
      </section>
    </div>
  );
}
