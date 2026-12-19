// What is happening at each table right now, drawn over the floor plan (Person D).
// Goes inside <FloorPlanCanvas>, above C's <GuestLayer>.
//   red pulsing   guests at this table reported a problem (open alert)
//   amber         a seat is being held for a late guest
//   grey dashed   a seat was released
//   green         a free seat is on offer to the standby list
import { useEffect, useRef, type ReactNode } from "react";
import Konva from "konva";
import { Circle, Group, Label, Layer, Tag, Text } from "react-konva";
import { useFloorPlan } from "@/components/floorplan/FloorPlanCanvas";
import type { Table } from "@/types";

export const LIVE_COLOURS = { alert: "#DC2626", held: "#D97706", released: "#6B7280", offered: "#16A34A" };

export interface TableMarks {
  alert: Set<string>;
  held: Map<string, number>;
  released: Map<string, number>;
  offered: Set<string>;
}

/** A table's marks grow into place, so the eye catches the table whose seat just changed hands. */
function Mark({ x, y, children }: { x: number; y: number; children: ReactNode }) {
  const group = useRef<Konva.Group>(null);
  useEffect(() => {
    const node = group.current;
    if (!node || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    node.setAttrs({ scaleX: 1.7, scaleY: 1.7, opacity: 0 });
    node.to({ scaleX: 1, scaleY: 1, opacity: 1, duration: 0.45, easing: Konva.Easings.BackEaseOut });
  }, []);
  return <Group ref={group} x={x} y={y}>{children}</Group>;
}

export function LiveLayer({ tables, marks }: { tables: Table[]; marks: TableMarks }) {
  const { toPx, mToPx } = useFloorPlan();
  const pulses = useRef<Konva.Group>(null);
  const alertCount = marks.alert.size;

  useEffect(() => {
    const group = pulses.current;
    if (!group || !alertCount || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const animation = new Konva.Animation((frame) => {
      const wave = ((frame?.time ?? 0) % 1400) / 1400;
      group.getChildren().forEach((ring) => {
        ring.scale({ x: 1 + wave * 0.45, y: 1 + wave * 0.45 });
        ring.opacity(1 - wave);
      });
    }, group.getLayer());
    animation.start();
    return () => {
      animation.stop();
    };
  }, [alertCount]);

  const flagged = tables.filter((t) => marks.alert.has(t.id));
  return (
    <Layer listening={false}>
      {tables.map((t) => {
        const p = toPx(t.x, t.y);
        const [held, released] = [marks.held.get(t.id) ?? 0, marks.released.get(t.id) ?? 0];
        const offered = marks.offered.has(t.id);
        if (!held && !released && !offered) return null;
        const count = held || released;
        // The key changes with the status, so each change of hands plays the entrance again.
        return (
          <Mark key={`${t.id}-${held ? "h" : released ? "r" : ""}${offered ? "o" : ""}`} x={p.x} y={p.y}>
            {held > 0 && <Circle radius={mToPx(2.0)} stroke={LIVE_COLOURS.held} strokeWidth={4} />}
            {!held && released > 0 && <Circle radius={mToPx(2.0)} stroke={LIVE_COLOURS.released} strokeWidth={3} dash={[7, 5]} />}
            {offered && <Circle radius={mToPx(2.3)} stroke={LIVE_COLOURS.offered} strokeWidth={4} />}
            {count > 0 && (
              <Label x={mToPx(1.5)} y={-mToPx(2.2)}>
                <Tag fill={held ? LIVE_COLOURS.held : LIVE_COLOURS.released} cornerRadius={8} />
                <Text text={String(count)} fill="#FFFFFF" fontSize={11} fontStyle="bold" padding={3} />
              </Label>
            )}
          </Mark>
        );
      })}
      {flagged.map((t) => {
        const p = toPx(t.x, t.y);
        return <Circle key={t.id} x={p.x} y={p.y} radius={mToPx(2.5)} fill="#DC262626" stroke={LIVE_COLOURS.alert} strokeWidth={4} />;
      })}
      <Group ref={pulses}>
        {flagged.map((t) => {
          const p = toPx(t.x, t.y);
          return <Circle key={t.id} x={p.x} y={p.y} radius={mToPx(2.5)} stroke={LIVE_COLOURS.alert} strokeWidth={3} />;
        })}
      </Group>
    </Layer>
  );
}

export default LiveLayer;
