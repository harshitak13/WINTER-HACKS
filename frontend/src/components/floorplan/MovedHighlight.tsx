import { useEffect, useMemo, useRef } from "react";
import Konva from "konva";
import { Arrow, Circle, Group, Layer } from "react-konva";
import { useFloorPlan } from "@/components/floorplan/FloorPlanCanvas";
import { DOT_M, seatPositions } from "@/components/floorplan/GuestLayer";
import type { Guest, Plan, Table } from "@/types";

const TABLE_EDGE_M = 2.1; // arrows start and end just outside the ring of guests

interface Props {
  guests: Guest[];
  plan: Plan;
  previous?: Plan | null;
  tables: Table[];
}

/** Pulsing rings on moved guests, and one dashed arrow for each old table -> new table. */
export function MovedHighlight({ guests, plan, previous, tables }: Props) {
  const { toPx, mToPx } = useFloorPlan();
  const rings = useRef<Konva.Group>(null);
  const seats = useMemo(() => seatPositions(guests, plan.assign, tables), [guests, plan.assign, tables]);
  const moved = plan.moved.flatMap((id) => seats.get(id) ?? []);

  useEffect(() => {
    const group = rings.current;
    if (!group || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const pulse = new Konva.Animation((frame) => {
      const wave = (Math.sin((frame?.time ?? 0) / 220) + 1) / 2;
      group.getChildren().forEach((ring) => {
        ring.scale({ x: 1 + wave * 0.5, y: 1 + wave * 0.5 });
      });
      group.opacity(1 - wave * 0.6);
    }, group.getLayer());
    pulse.start();
    return () => {
      pulse.stop();
    };
  }, []);

  const byId = new Map(tables.map((t) => [t.id, t]));
  const routes = new Map<string, { from: Table; to: Table; count: number }>();
  for (const seat of moved) {
    const from = byId.get(previous?.assign[seat.guest.id] ?? "");
    const to = byId.get(seat.tableId);
    if (!from || !to || from === to) continue;
    const key = `${from.id}>${to.id}`;
    routes.set(key, { from, to, count: (routes.get(key)?.count ?? 0) + 1 });
  }

  return (
    <Layer listening={false}>
      {[...routes].map(([key, { from, to, count }]) => {
        const length = Math.hypot(to.x - from.x, to.y - from.y) || 1;
        const [ux, uy] = [(to.x - from.x) / length, (to.y - from.y) / length];
        const gap = Math.min(TABLE_EDGE_M, length / 3);
        const a = toPx(from.x + ux * gap, from.y + uy * gap);
        const b = toPx(to.x - ux * gap, to.y - uy * gap);
        return (
          <Arrow
            key={key} points={[a.x, a.y, b.x, b.y]} stroke="#7A1F3D" fill="#7A1F3D" dash={[8, 5]}
            strokeWidth={1.5 + Math.min(count, 6) * 0.4} pointerLength={8} pointerWidth={8} opacity={0.85}
          />
        );
      })}
      <Group ref={rings}>
        {moved.map((seat) => (
          <Circle key={seat.guest.id} {...toPx(seat.x, seat.y)} radius={mToPx(DOT_M * 1.7)} stroke="#F2A541" strokeWidth={3} />
        ))}
      </Group>
    </Layer>
  );
}

export default MovedHighlight;
