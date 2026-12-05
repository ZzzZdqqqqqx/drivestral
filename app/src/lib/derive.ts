import type { MissionView, ZoneForecast } from "./mission";
import { sum } from "./api";

export type Sim = { trips_per_vehicle_h: number; cost_per_reposition_usd: number; assumptions: string[] };
export const DEFAULT_SIM: Sim = { trips_per_vehicle_h: 2.5, cost_per_reposition_usd: 12, assumptions: [] };

export type ZoneRow = {
  zone: ZoneForecast;
  peakIdx: number;
  q10: number; q50: number; q90: number; supply: number;
  total50: number; totalNaive: number; surge: number;
  gap50: number; gap90: number; veh50: number; veh90: number;
  risk: "low" | "medium" | "high";
  anomaly?: number; pastCoverage?: number | null; interval?: number;
  reasons: string[];
};

export function zoneRows(v: MissionView, sim: Sim): ZoneRow[] {
  const zones = v.forecast?.zones ?? [];
  const evalBy = new Map<string, any>((v.evaluation?.zones ?? []).map((z: any) => [z.zone_id, z]));
  return zones.map((z) => {
    const peakIdx = z.q90.indexOf(Math.max(...z.q90));
    const gaps50 = z.q50.map((q, i) => q - z.naive[i]);
    const gaps90 = z.q90.map((q, i) => q - z.naive[i]);
    const gap50 = Math.max(0, ...gaps50);
    const gap90 = Math.max(0, ...gaps90);
    const total50 = sum(z.q50), totalNaive = sum(z.naive);
    const surge = totalNaive > 0 ? total50 / totalNaive - 1 : 0;
    const e = evalBy.get(z.zone_id);
    const reasons: string[] = [];
    let risk: ZoneRow["risk"] = "low";
    if (e) {
      if (e.anomaly_score >= 0.5) { risk = "high"; reasons.push(`${Math.round(e.anomaly_score * 100)}% of last day outside Q10–Q90`); }
      else if (e.anomaly_score >= 0.3) { risk = "medium"; reasons.push("unusual last day"); }
      if (e.past_q90_coverage != null && e.past_q90_coverage < 0.8) { risk = "high"; reasons.push(`past Q90 coverage ${Math.round(e.past_q90_coverage * 100)}%`); }
      if (e.interval_ratio > 1.2 && risk === "low") { risk = "medium"; reasons.push("wide range"); }
    }
    if (surge > 0.25) { if (risk === "low") risk = "medium"; reasons.push(`+${Math.round(surge * 100)}% vs last week`); }
    return {
      zone: z, peakIdx, q10: z.q10[peakIdx], q50: z.q50[peakIdx], q90: z.q90[peakIdx], supply: z.naive[peakIdx],
      total50, totalNaive, surge, gap50, gap90,
      veh50: Math.ceil(gap50 / sim.trips_per_vehicle_h), veh90: Math.ceil(gap90 / sim.trips_per_vehicle_h),
      risk, anomaly: e?.anomaly_score, pastCoverage: e?.past_q90_coverage, interval: e?.interval_ratio, reasons,
    };
  }).sort((a, b) => b.gap90 - a.gap90 || b.total50 - a.total50);
}

export function cityTotals(v: MissionView) {
  const zones = v.forecast?.zones ?? [];
  if (!zones.length) return null;
  const H = zones[0].ts.length;
  const hourly50 = Array.from({ length: H }, (_, h) => sum(zones.map((z) => z.q50[h])));
  const hourly90 = Array.from({ length: H }, (_, h) => sum(zones.map((z) => z.q90[h])));
  const hourlyNaive = Array.from({ length: H }, (_, h) => sum(zones.map((z) => z.naive[h])));
  const peak = hourly50.indexOf(Math.max(...hourly50));
  return {
    q10: sum(zones.flatMap((z) => z.q10)), q50: sum(hourly50), q90: sum(hourly90), naive: sum(hourlyNaive),
    hourly50, hourly90, hourlyNaive, peak, peakTs: zones[0].ts[peak], hours: H, zones: zones.length,
  };
}

/** Unserved pickups if demand lands on Q90, with no repositioning (simulated supply = last week). */
export function unservedAtQ90NoAction(v: MissionView) {
  return sum((v.forecast?.zones ?? []).flatMap((z) => z.q90.map((q, i) => Math.max(0, q - z.naive[i]))));
}
