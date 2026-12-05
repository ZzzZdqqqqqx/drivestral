import { useEffect, useMemo, useState } from "react";
import { Map, MapControls, MapGeoJSON } from "@/components/ui/map";
import { cn } from "@/lib/utils";
import { num, signedPct } from "@/lib/api";

export type ZoneValue = { zone_id: string; value: number; label?: string; detail?: string; surge?: number | null };

let geoCache: Promise<any> | null = null;
const loadGeo = () => (geoCache ??= fetch("/nyc-taxi-zones.geojson").then((r) => r.json()));

/** NYC TLC zones coloured by a value (pickups), mapcn + MapLibre. Grey = not forecast. */
export default function ZoneMap({ values, onPick, active, className, focusManhattan, unit = "pickups" }: {
  values: ZoneValue[]; onPick?: (zone_id: string) => void; active?: string; className?: string;
  focusManhattan?: boolean; unit?: string;
}) {
  const [geo, setGeo] = useState<any>(null);
  const [hover, setHover] = useState<any>(null);
  useEffect(() => { loadGeo().then(setGeo); }, []);

  const data = useMemo(() => {
    if (!geo) return null;
    const max = Math.max(1, ...values.map((v) => v.value));
    const by = new globalThis.Map(values.map((v) => [v.zone_id, v]));
    return {
      ...geo,
      features: geo.features.map((f: any) => {
        const v = by.get(f.properties.zone_id);
        return { ...f, properties: { ...f.properties, v: v ? v.value / max : -1, raw: v?.value ?? null,
          surge: v?.surge ?? null, active: f.properties.zone_id === active ? 1 : 0 } };
      }),
    };
  }, [geo, values, active]);

  return (
    <div className={cn("relative h-[440px] overflow-hidden border border-ink/10 bg-paper", className)}>
      <Map theme="light" center={focusManhattan ? [-73.975, 40.755] : [-73.93, 40.725]} zoom={focusManhattan ? 11.3 : 10.15}
        attributionControl={{ compact: true }} scrollZoom={false} dragRotate={false}>
        {data && (
          <MapGeoJSON id="zones" data={data} interactive promoteId="location_id"
            fillPaint={{
              "fill-color": ["case", ["<", ["get", "v"], 0], "rgba(17,17,17,0.05)",
                ["interpolate", ["linear"], ["get", "v"], 0, "#fff6d6", 0.25, "#fbd76a", 0.5, "#f7b500", 0.78, "#8a6400", 1, "#111111"]],
              "fill-opacity": ["case", ["<", ["get", "v"], 0], 0.6, 0.86],
            }}
            fillHoverPaint={{ "fill-opacity": 1 }}
            linePaint={{
              "line-color": ["case", ["==", ["get", "active"], 1], "#111111", "rgba(17,17,17,0.25)"],
              "line-width": ["case", ["==", ["get", "active"], 1], 3, 0.5],
            }}
            onHover={(e) => setHover(e ? e.feature.properties : null)}
            onClick={(e) => e.feature.properties && onPick?.(e.feature.properties.zone_id)} />
        )}
        <MapControls position="bottom-right" showZoom />
      </Map>
      {hover && (
        <div className="pointer-events-none absolute top-3 left-3 z-10 min-w-[200px] border-2 border-ink bg-paper p-3 shadow-[4px_4px_0_0_var(--dv-ink)]">
          <div className="font-mono text-[10px] tracking-[0.06em] text-muted-foreground uppercase">{hover.borough}</div>
          <div className="text-heading">{hover.zone}</div>
          {hover.raw != null ? (
            <div className="mt-1 text-label"><b className="dv-number">{num(hover.raw)}</b> {unit}
              {hover.surge != null && <span className={cn("ml-2 font-mono text-[11px]", hover.surge > 0.15 ? "text-negative" : "text-muted-foreground")}>{signedPct(hover.surge)} vs last wk</span>}</div>
          ) : <div className="mt-1 text-label text-muted-foreground">not in this forecast</div>}
        </div>
      )}
      <div className="pointer-events-none absolute bottom-3 left-3 z-10 flex items-center gap-1.5 bg-paper/90 px-2 py-1 font-mono text-[10px] text-muted-foreground">
        <span>low</span>
        {["#fff6d6", "#fbd76a", "#f7b500", "#8a6400", "#111111"].map((c) => <span key={c} className="h-2.5 w-5" style={{ background: c }} />)}
        <span>high Q50</span>
      </div>
    </div>
  );
}
