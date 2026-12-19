// "Print QR cards": one card per table, 2 x 3 on an A4 page (Person D).
// Guests scan the card to say 🥶 too cold / 🔊 too loud / ♿ need a chair.
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { QRCodeSVG } from "qrcode.react";
import { Printer } from "lucide-react";
import { Button, Dialog } from "@/components/ui";
import { Toran } from "@/components/brand/Toran";
import { translate, useLang } from "@/i18n";
import { tableNumber } from "@/lib/format";
import type { Table } from "@/types";

const CARD_LANGS = ["en", "hi", "te"] as const;

/** One table card. Printed cards are read by every guest, so the line is in all three languages. */
function Card({ eventId, eventName, table, size }: { eventId: string; eventName: string; table: Table; size: number }) {
  const { t } = useLang();
  const n = tableNumber(table.id);
  const url = `${window.location.origin}/t/${eventId}/${table.id}`;
  return (
    <div className="qr-card overflow-hidden rounded-2xl border-2 border-maroon bg-white text-center">
      <Toran height={22} />
      <div className="mx-1.5 mb-1.5 flex flex-col items-center gap-1 rounded-xl border border-marigold px-2 pb-2 pt-1">
        <p className="font-display text-xs font-semibold text-maroon">{eventName}</p>
        <p className="font-display text-4xl font-bold leading-none text-gray-900">Table {n}</p>
        <QRCodeSVG value={url} size={size} level="M" fgColor="#3F0F21" title={t("qr.codeTitle", { n })} />
        <div className="leading-tight">
          {CARD_LANGS.map((l) => (
            <p key={l} lang={l} className={l === "en" ? "text-sm font-semibold text-gray-900" : "text-xs text-gray-800"} style={{ lineHeight: 1.3 }}>
              {translate(l, "qr.scan")}
            </p>
          ))}
        </div>
        <p aria-hidden className="text-base leading-none">🥶 🔊 ♿</p>
      </div>
    </div>
  );
}

interface Props {
  open: boolean;
  onClose: () => void;
  eventId: string;
  eventName: string;
  tables: Table[];
}

export function QrCardsDialog({ open, onClose, eventId, eventName, tables }: Props) {
  const [printing, setPrinting] = useState(false);
  const { t } = useLang();

  // The sheet is rendered straight into <body>; print CSS hides everything else (see index.css).
  useEffect(() => {
    if (!printing) return;
    document.body.classList.add("printing-qr");
    const done = () => setPrinting(false);
    window.addEventListener("afterprint", done);
    const frame = requestAnimationFrame(() => window.print());
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("afterprint", done);
      document.body.classList.remove("printing-qr");
    };
  }, [printing]);

  return (
    <>
      <Dialog
        open={open} onClose={onClose} title={t("qr.title", { n: tables.length })} className="sm:max-w-3xl"
        footer={(
          <>
            <Button variant="ghost" onClick={onClose}>{t("common.close")}</Button>
            <Button onClick={() => setPrinting(true)}><Printer className="h-4 w-4" aria-hidden /> {t("qr.print")}</Button>
          </>
        )}
      >
        <p className="mb-3 text-sm text-gray-700">{t("qr.hint")}</p>
        <div className="grid max-h-[60vh] grid-cols-1 gap-3 overflow-y-auto sm:grid-cols-2 lg:grid-cols-3">
          {tables.map((tb) => <Card key={tb.id} eventId={eventId} eventName={eventName} table={tb} size={112} />)}
        </div>
      </Dialog>
      {printing && createPortal(
        <div className="qr-print-sheet">
          {tables.map((tb) => <Card key={tb.id} eventId={eventId} eventName={eventName} table={tb} size={150} />)}
        </div>,
        document.body,
      )}
    </>
  );
}

export default QrCardsDialog;
