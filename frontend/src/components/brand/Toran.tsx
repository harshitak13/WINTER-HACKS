// A toran: the string of marigolds and mango leaves hung over the doorway at an Indian wedding.
// It is the app's one decorative motif: top of the guest page, the login page and the printed table cards.
import { useId } from "react";
import { cn } from "@/components/ui/cn";

interface Props {
  /** Height in px; the garland scales with it. */
  height?: number;
  className?: string;
}

const PETALS = [0, 60, 120, 180, 240, 300];

function Marigold({ x, y }: { x: number; y: number }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      {PETALS.map((a) => (
        <circle key={a} cx={Math.cos((a * Math.PI) / 180) * 4.2} cy={Math.sin((a * Math.PI) / 180) * 4.2} r="4" fill="#F2A541" />
      ))}
      {PETALS.map((a) => (
        <circle key={a} cx={Math.cos(((a + 30) * Math.PI) / 180) * 2.4} cy={Math.sin(((a + 30) * Math.PI) / 180) * 2.4} r="2.8" fill="#F7BC62" />
      ))}
      <circle r="2.2" fill="#D98A1F" />
    </g>
  );
}

function Leaf({ x, y }: { x: number; y: number }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <path d="M0 0 C-5.5 8 -5 19 0 27 C5 19 5.5 8 0 0 Z" fill="#3F7D3A" />
      <path d="M0 3 V23" stroke="#2C5C29" strokeWidth="0.8" strokeLinecap="round" />
    </g>
  );
}

export function Toran({ height = 44, className }: Props) {
  const id = useId();
  const tile = 56; // one swag of the string: leaf, marigold, leaf, marigold
  const scale = height / 44;
  return (
    <svg aria-hidden width="100%" height={height} className={cn("block", className)}>
      <defs>
        <pattern id={id} width={tile * scale} height={height} patternUnits="userSpaceOnUse">
          <g transform={`scale(${scale})`}>
            <path d={`M0 5 Q${tile / 2} 15 ${tile} 5`} fill="none" stroke="#7A1F3D" strokeWidth="1.6" />
            <Leaf x={0} y={5} />
            <Leaf x={tile} y={5} />
            <Marigold x={14} y={15} />
            <Leaf x={28} y={11} />
            <Marigold x={42} y={15} />
          </g>
        </pattern>
      </defs>
      <rect width="100%" height={height} fill={`url(#${CSS.escape(id)})`} />
    </svg>
  );
}

export default Toran;
