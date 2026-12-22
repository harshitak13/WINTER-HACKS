// STAND-IN written by Person D (guest page and kiosk need it). Person A owns this file
// (branch venue/editor-ui). Same props as contract 11.3: <MiniMap venue={venue} tableId="T07" />.
import { useEffect, useRef } from "react";
import Konva from "konva";
import { Circle, Layer } from "react-konva";
import { FloorPlanCanvas, TABLE_R_M, useFloorPlan } from "@/components/floorplan/FloorPlanCanvas";
import type { Venue } from "@/types";

function Marker({ venue, tableId }: { venue: Venue; tableId: string }) {
  const { toPx, mToPx } = useFloorPlan();
  const ring = useRef<Konva.Circle>(null);
  const table = venue.tables.find((t) => t.id === tableId);

  useEffect(() => {
    const node = ring.current;
    if (!node || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const pulse = new Konva.Animation((frame) => {
      const wave = ((frame?.time ?? 0) % 1600) / 1600;
      node.scale({ x: 1 + wave * 1.4, y: 1 + wave * 1.4 });
      node.opacity(1 - wave);
    }, node.getLayer());
    pulse.start();
    return () => {
      pulse.stop();
    };
  }, [tableId]);

  if (!table) return null;
  const p = toPx(table.x, table.y);
  const r = mToPx(TABLE_R_M);
  return (
    <Layer listening={false}>
      <Circle ref={ring} x={p.x} y={p.y} radius={r + 4} stroke="#7A1F3D" strokeWidth={3} />
      <Circle x={p.x} y={p.y} radius={r + 3} stroke="#7A1F3D" strokeWidth={4} fill="#F2A54166" />
    </Layer>
  );
}

/** A small read-only map with a pulsing ring on one table. */
export function MiniMap({ venue, tableId, height = 300 }: { venue: Venue; tableId: string; height?: number }) {
  return (
    <FloorPlanCanvas venue={venue} view="none" height={height}>
      <Marker venue={venue} tableId={tableId} />
    </FloorPlanCanvas>
  );
}

export default MiniMap;
