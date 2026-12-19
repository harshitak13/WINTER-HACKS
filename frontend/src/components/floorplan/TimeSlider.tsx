// STAND-IN written by Person D so C's Plan page builds. Person A owns this file (branch venue/editor-ui).
import { useEffect, useState } from "react";
import { Pause, Play } from "lucide-react";

export const HOURS = [18, 19, 20, 21, 22, 23, 24, 25, 26];

/** 18 -> "6 PM", 24 -> "12 AM", 26 -> "2 AM". */
export function hourLabel(hour: number): string {
  const h = hour % 24;
  return `${h % 12 === 0 ? 12 : h % 12} ${h < 12 ? "AM" : "PM"}`;
}

export function TimeSlider({ hour, onChange }: { hour: number; onChange: (hour: number) => void }) {
  const [playing, setPlaying] = useState(false);

  useEffect(() => {
    if (!playing) return;
    const timer = setTimeout(() => onChange(hour >= 26 ? 18 : hour + 1), 1200);
    return () => clearTimeout(timer);
  }, [playing, hour, onChange]);

  return (
    <div className="flex items-center gap-3">
      <button
        type="button" onClick={() => setPlaying((p) => !p)} aria-label={playing ? "Pause" : "Play the night hour by hour"}
        className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-maroon text-white"
      >
        {playing ? <Pause className="h-4 w-4" aria-hidden /> : <Play className="h-4 w-4" aria-hidden />}
      </button>
      <div className="min-w-0 flex-1">
        <input
          type="range" min={18} max={26} step={1} value={hour} aria-label="Hour of the night" aria-valuetext={hourLabel(hour)}
          onChange={(e) => onChange(Number(e.target.value))}
          className="h-2 w-full cursor-pointer appearance-none rounded-full bg-cream-dark accent-maroon"
        />
        <div className="mt-1 flex justify-between text-[11px] text-gray-600">
          {HOURS.map((h) => (
            <span key={h} className={h === hour ? "font-bold text-maroon" : undefined}>{hourLabel(h)}</span>
          ))}
        </div>
      </div>
    </div>
  );
}

export default TimeSlider;
