// STAND-IN written by Person D so the app builds and the live pages can show the venue.
// Person A owns this file (branch venue/editor-ui) and replaces it with the full editor
// (dragging, HeatLayer legend, smoke plumes). Props and useFloorPlan() are contract 11.3,
// so C's GuestLayer and D's live layers work with either version. `editable` is accepted
// here but dragging is not implemented in the stand-in.
import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Circle, Group, Layer, Line, Rect, Stage, Text } from "react-konva";
import type { Feature, FeatureType, Scores, Table, TableScore, Venue } from "@/types";

export type FloorPlanView = "warmth" | "noise" | "smoke" | "none";

interface FloorPlanContext {
  /** Venue metres -> canvas pixels. */
  toPx: (x: number, y: number) => { x: number; y: number };
  mToPx: (metres: number) => number;
  scale: number;
}

const Ctx = createContext<FloorPlanContext | null>(null);

export function useFloorPlan(): FloorPlanContext {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useFloorPlan must be used inside <FloorPlanCanvas>");
  return ctx;
}

interface Props {
  venue: Venue;
  scores?: Scores;
  view?: FloorPlanView;
  editable?: boolean;
  onVenueChange?: (venue: Venue) => void;
  selectedTableId?: string;
  highlightTableIds?: string[];
  onTableClick?: (tableId: string) => void;
  height?: number;
  children?: ReactNode;
}

const GROUND: Record<Venue["type"], string> = {
  open_lawn: "#E3EFD9",
  farmhouse: "#E3EFD9",
  rooftop: "#E7E5E4",
  tent: "#F5ECD9",
  banquet_hall: "#ECECEC",
};

const ICON: Record<FeatureType, string> = {
  gate: "🚪", open_side: "", stage: "🎭", mandap: "⛩️", dj_speaker: "🎤", dance_floor: "💃", buffet: "🍛",
  heater: "🔥", angithi: "🪔", bonfire: "🔥", washroom: "🚻", ramp: "♿", pillar: "", entrance_kiosk: "🎙️",
};

const AREA_FILL: Partial<Record<FeatureType, string>> = {
  stage: "#E9D5FF", mandap: "#FDE68A", dance_floor: "#FBCFE8", buffet: "#FED7AA",
};

export const TABLE_R_M = 1.05;

function mix(a: string, b: string, t: number): string {
  const p = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  const [x, y] = [p(a), p(b)];
  const k = Math.min(1, Math.max(0, t));
  return `rgb(${x.map((v, i) => Math.round(v + (y[i] - v) * k)).join(",")})`;
}

/** Contract 11.5: warmth <10 blue, 10-14 yellow, >14 orange; noise <70 green, 70-80 yellow, >80 red. */
export function tableColour(view: FloorPlanView, score: TableScore | undefined): string {
  if (view === "none" || !score) return "#FFFFFF";
  if (view === "warmth") {
    // Blue straight to yellow passes through a muddy olive, so the cool half goes via pale tints.
    const w = score.warmth;
    if (w < 10) return mix("#3B82F6", "#A9C9F7", (w - 7) / 3);
    if (w < 11.5) return mix("#A9C9F7", "#F6E7A1", (w - 10) / 1.5);
    if (w < 13) return mix("#F6E7A1", "#FACC15", (w - 11.5) / 1.5);
    return mix("#FACC15", "#F97316", (w - 13) / 3);
  }
  if (view === "noise") {
    const n = score.noise;
    return n < 75 ? mix("#22C55E", "#FACC15", (n - 65) / 10) : mix("#FACC15", "#EF4444", (n - 75) / 10);
  }
  return mix("#FFFFFF", "#6B7280", score.smoke);
}

const tableNumber = (id: string) => id.replace(/^T0*/, "") || id;

/** How far each heat source reaches, in metres. */
const GLOW_M: Partial<Record<FeatureType, number>> = { heater: 5, angithi: 4, bonfire: 7.5 };

function HeatGlow({ f }: { f: Feature }) {
  const { toPx, mToPx } = useFloorPlan();
  const reach = GLOW_M[f.type];
  if (!reach) return null;
  const p = toPx(f.x ?? 0, f.y ?? 0);
  const r = mToPx(reach);
  return (
    <Circle
      x={p.x} y={p.y} radius={r} listening={false}
      fillRadialGradientStartRadius={0} fillRadialGradientEndRadius={r}
      fillRadialGradientColorStops={[0, "rgba(249,115,22,0.42)", 0.45, "rgba(250,204,21,0.2)", 1, "rgba(250,204,21,0)"]}
    />
  );
}

function FeatureShape({ f }: { f: Feature }) {
  const { toPx, mToPx } = useFloorPlan();
  if (f.type === "open_side" && f.from && f.to) {
    const [a, b] = [toPx(f.from[0], f.from[1]), toPx(f.to[0], f.to[1])];
    return <Line points={[a.x, a.y, b.x, b.y]} stroke="#0EA5E9" strokeWidth={3} dash={[10, 8]} listening={false} />;
  }
  if (f.type === "pillar") {
    const p = toPx(f.x ?? 0, f.y ?? 0);
    return <Circle x={p.x} y={p.y} radius={mToPx(f.r ?? 0.4)} fill="#44403C" listening={false} />;
  }
  if (f.w && f.h) {
    const p = toPx(f.x ?? 0, f.y ?? 0);
    const [w, h] = [mToPx(f.w), mToPx(f.h)];
    const label = `${ICON[f.type]} ${f.label ?? f.id}`.trim();
    return (
      <Group listening={false}>
        <Rect x={p.x} y={p.y} width={w} height={h} cornerRadius={6} fill={AREA_FILL[f.type] ?? "#E5E7EB"} stroke="#00000022" strokeWidth={1} />
        <Text x={p.x} y={p.y} width={w} height={h} text={label} align="center" verticalAlign="middle" fontSize={Math.max(10, Math.min(15, w / 9))} fill="#44403C" />
      </Group>
    );
  }
  const p = toPx(f.x ?? 0, f.y ?? 0);
  const size = Math.max(12, mToPx(f.type === "bonfire" ? 2.2 : f.type === "heater" || f.type === "angithi" ? 1.15 : 1.5));
  const tag = f.type === "heater" || f.type === "angithi" || f.type === "gate" ? f.id : "";
  return (
    <Group listening={false}>
      <Text x={p.x - size} y={p.y - size} width={size * 2} height={size * 2} text={ICON[f.type]} fontSize={size} align="center" verticalAlign="middle" />
      {tag && <Text x={p.x - 20} y={p.y + size * 0.55} width={40} text={tag} fontSize={9} align="center" fill="#57534E" />}
    </Group>
  );
}

function TableShape({ table, fill, selected, highlighted, onClick }: {
  table: Table; fill: string; selected: boolean; highlighted: boolean; onClick?: (id: string) => void;
}) {
  const { toPx, mToPx } = useFloorPlan();
  const p = toPx(table.x, table.y);
  const r = mToPx(TABLE_R_M);
  const click = onClick ? () => onClick(table.id) : undefined;
  return (
    <Group
      x={p.x} y={p.y} onClick={click} onTap={click} listening={!!onClick}
      onMouseEnter={(e) => { const box = e.target.getStage()?.container(); if (box && onClick) box.style.cursor = "pointer"; }}
      onMouseLeave={(e) => { const box = e.target.getStage()?.container(); if (box) box.style.cursor = "default"; }}
    >
      {highlighted && <Circle radius={r + 5} stroke="#F2A541" strokeWidth={4} listening={false} />}
      <Circle
        radius={r} fill={fill}
        stroke={selected ? "#7A1F3D" : table.locked ? "#D4A017" : "#78716C"}
        strokeWidth={selected ? 3.5 : table.locked ? 2.5 : 1.2}
        dash={table.buffer ? [5, 4] : undefined}
      />
      <Text
        x={-r} y={-r} width={r * 2} height={r * 2} align="center" verticalAlign="middle" listening={false}
        text={tableNumber(table.id)} fontSize={Math.max(9, r * 0.85)} fontStyle="bold" fill="#1C1917"
      />
    </Group>
  );
}

export function FloorPlanCanvas({
  venue, scores, view = "none", selectedTableId, highlightTableIds, onTableClick, height = 600, children,
}: Props) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    setWidth(el.clientWidth);
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const ctx = useMemo<FloorPlanContext & { w: number; h: number }>(() => {
    const pad = 14;
    const scale = Math.max(0.1, Math.min((width - pad * 2) / venue.size.w, (height - pad * 2) / venue.size.h));
    const [w, h] = [venue.size.w * scale, venue.size.h * scale];
    const ox = Math.max(pad, (width - w) / 2);
    return { scale, w, h, mToPx: (m) => m * scale, toPx: (x, y) => ({ x: ox + x * scale, y: pad + y * scale }) };
  }, [width, height, venue.size.w, venue.size.h]);

  const highlighted = useMemo(() => new Set(highlightTableIds ?? []), [highlightTableIds]);
  const origin = ctx.toPx(0, 0);

  return (
    <div ref={box} className="relative w-full overflow-hidden rounded-xl" style={{ height: width ? ctx.h + 28 : height }}>
      {width > 0 && (
        <Stage width={width} height={ctx.h + 28}>
          <Ctx.Provider value={ctx}>
            <Layer>
              <Rect x={origin.x} y={origin.y} width={ctx.w} height={ctx.h} fill={GROUND[venue.type] ?? "#ECECEC"} cornerRadius={10} listening={false} />
              {view !== "noise" && view !== "smoke" && venue.features.map((f) => <HeatGlow key={`glow-${f.id}`} f={f} />)}
              {venue.features.map((f) => <FeatureShape key={f.id} f={f} />)}
              {venue.tables.map((t) => (
                <TableShape
                  key={t.id} table={t} fill={tableColour(view, scores?.tables[t.id])}
                  selected={t.id === selectedTableId} highlighted={highlighted.has(t.id)} onClick={onTableClick}
                />
              ))}
            </Layer>
            {children}
          </Ctx.Provider>
        </Stage>
      )}
    </div>
  );
}

export default FloorPlanCanvas;
