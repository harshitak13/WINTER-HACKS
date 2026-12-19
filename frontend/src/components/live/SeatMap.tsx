// The guest's map (Person D): zoomed in on their own table, because the whole venue on a phone
// is too small to read. One tap shows the whole venue and back.
import { useMemo, useState } from "react";
import { Maximize2, ZoomIn } from "lucide-react";
import { MiniMap } from "@/components/floorplan/MiniMap";
import { useLang } from "@/i18n";
import { cropVenue } from "@/lib/venue";
import type { Venue } from "@/types";

export function SeatMap({ venue, tableId }: { venue: Venue; tableId: string }) {
  const { t } = useLang();
  const [whole, setWhole] = useState(false);
  const table = venue.tables.find((tb) => tb.id === tableId);
  const zoomed = useMemo(() => (table ? cropVenue(venue, table) : venue), [venue, table]);
  const canZoom = zoomed.size.w < venue.size.w || zoomed.size.h < venue.size.h;

  return (
    <div>
      <MiniMap venue={whole || !canZoom ? venue : zoomed} tableId={tableId} />
      {canZoom && (
        <div className="flex justify-center px-3 pb-3 pt-1">
          <button
            type="button" aria-pressed={whole} onClick={() => setWhole((v) => !v)}
            className="inline-flex min-h-11 items-center gap-2 rounded-full border border-maroon/30 px-4 text-base font-semibold text-maroon active:bg-cream"
          >
            {whole ? <ZoomIn className="h-4 w-4 shrink-0" aria-hidden /> : <Maximize2 className="h-4 w-4 shrink-0" aria-hidden />}
            {whole ? t("g.mapZoom") : t("g.mapWhole")}
          </button>
        </div>
      )}
    </div>
  );
}

export default SeatMap;
