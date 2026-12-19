import { useMemo, useState } from "react";
import type { KonvaEventObject } from "konva/lib/Node";
import { Circle, Group, Label, Layer, Tag, Text } from "react-konva";
import { useFloorPlan } from "@/components/floorplan/FloorPlanCanvas";
import type { Guest, Need, Plan, Table } from "@/types";

const SIDE_COLOUR = { bride: "#E11D48", groom: "#2563EB" };
const NEED_ICON: Partial<Record<Need, string>> = { wheelchair: "♿", infant: "👶", asthma: "🫁", pregnant: "🤰" };
const SEAT_RING_M = 1.5;
const MIN_POSITIONS = 12;
export const DOT_M = 0.34;

export interface Seat {
  guest: Guest;
  tableId: string;
  x: number; // metres
  y: number;
}

/** Where every seated guest's dot goes. Families sit side by side. */
export function seatPositions(guests: Guest[], assign: Record<string, string>, tables: Table[]): Map<string, Seat> {
  const byTable = new Map<string, Guest[]>();
  for (const g of guests) {
    const t = assign[g.id];
    if (t) byTable.set(t, [...(byTable.get(t) ?? []), g]);
  }
  const seats = new Map<string, Seat>();
  for (const t of tables) {
    const here = (byTable.get(t.id) ?? []).sort((a, b) => a.familyId.localeCompare(b.familyId) || a.id.localeCompare(b.id));
    const places = Math.max(MIN_POSITIONS, here.length);
    here.forEach((guest, i) => {
      const angle = (i / places) * 2 * Math.PI - Math.PI / 2;
      seats.set(guest.id, {
        guest, tableId: t.id, x: t.x + SEAT_RING_M * Math.cos(angle), y: t.y + SEAT_RING_M * Math.sin(angle),
      });
    });
  }
  return seats;
}

function setCursor(e: KonvaEventObject<MouseEvent>, cursor: string) {
  const box = e.target.getStage()?.container();
  if (box) box.style.cursor = cursor;
}

interface Props {
  guests: Guest[];
  plan: Plan;
  tables: Table[];
  /** When given, everyone else is dimmed. */
  highlightGuestIds?: string[];
  onGuestClick?: (guestId: string) => void;
}

/** One dot per guest around their table. Goes inside <FloorPlanCanvas>. */
export function GuestLayer({ guests, plan, tables, highlightGuestIds, onGuestClick }: Props) {
  const { toPx, mToPx } = useFloorPlan();
  const [hover, setHover] = useState<string | null>(null);
  const seats = useMemo(() => seatPositions(guests, plan.assign, tables), [guests, plan.assign, tables]);
  const singles = useMemo(() => new Set(tables.filter((t) => t.singles).map((t) => t.id)), [tables]);
  const lit = useMemo(() => (highlightGuestIds?.length ? new Set(highlightGuestIds) : null), [highlightGuestIds]);
  const r = mToPx(DOT_M);
  const hovered = hover ? seats.get(hover) : undefined;

  return (
    <Layer>
      {[...seats.values()].map(({ guest, tableId, x, y }) => {
        const p = toPx(x, y);
        const need = guest.needs.find((n) => NEED_ICON[n]);
        const icon = need ? NEED_ICON[need] : singles.has(tableId) ? "💘" : null;
        const open = (e: KonvaEventObject<Event>) => {
          e.cancelBubble = true; // the click is for the guest, not the table under them
          onGuestClick?.(guest.id);
        };
        return (
          <Group
            key={guest.id} x={p.x} y={p.y} opacity={lit && !lit.has(guest.id) ? 0.3 : 1}
            onMouseEnter={(e) => { setHover(guest.id); setCursor(e, "pointer"); }}
            onMouseLeave={(e) => { setHover(null); setCursor(e, "default"); }}
            onClick={open} onTap={open}
          >
            <Circle
              radius={r} fill={SIDE_COLOUR[guest.side]} stroke={guest.vipLock ? "#D4A017" : "#FFFFFF"}
              strokeWidth={guest.vipLock ? Math.max(2, r * 0.45) : 0.75} perfectDrawEnabled={false}
            />
            {icon && (
              <Text
                text={icon} fontSize={r * 1.9} width={r * 4} height={r * 4} offsetX={r * 2} offsetY={r * 2}
                align="center" verticalAlign="middle" listening={false} perfectDrawEnabled={false}
              />
            )}
          </Group>
        );
      })}
      {hovered && (
        <Label {...toPx(hovered.x, hovered.y - DOT_M)} listening={false}>
          <Tag fill="#1F2937" cornerRadius={4} pointerDirection="down" pointerWidth={8} pointerHeight={5} />
          <Text
            text={`${hovered.guest.name}, ${hovered.guest.age} · ${hovered.tableId}${hovered.guest.vipLock ? " · VIP" : ""}`}
            fill="#FFFFFF" fontSize={12} padding={6}
          />
        </Label>
      )}
    </Layer>
  );
}

export default GuestLayer;
