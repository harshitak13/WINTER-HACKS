// Small formatting helpers for the live pages (Person D). All times are IST.

/** "T03" -> "3". */
export function tableNumber(tableId: string | null | undefined): string {
  if (!tableId) return "?";
  return tableId.replace(/^T0*/, "") || tableId;
}

/** "20:30" -> "8:30 PM", "02:00" -> "2 AM". */
export function clock(hhmm: string | null | undefined): string {
  const m = /^(\d{1,2}):(\d{2})$/.exec(hhmm ?? "");
  if (!m) return hhmm ?? "";
  const [h, min] = [Number(m[1]), m[2]];
  return `${h % 12 === 0 ? 12 : h % 12}${min === "00" ? "" : `:${min}`} ${h < 12 ? "AM" : "PM"}`;
}

/** "20:30" + 90 -> "22:00" (wraps past midnight). */
export function addMinutes(hhmm: string, minutes: number): string {
  const [h, m] = hhmm.split(":").map(Number);
  const total = (((h * 60 + m + minutes) % 1440) + 1440) % 1440;
  return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}

/** An ISO timestamp -> "8:45 PM" on the venue's clock. */
export function isoClock(iso: string | null | undefined): string {
  const t = Date.parse(iso ?? "");
  if (Number.isNaN(t)) return "";
  return new Date(t).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit", hour12: true, timeZone: "Asia/Kolkata" }).toUpperCase();
}

/** "2 min ago", "just now", "1 h ago". */
export function ago(iso: string | null | undefined, now = Date.now()): string {
  const t = Date.parse(iso ?? "");
  if (Number.isNaN(t)) return "";
  const s = Math.max(0, Math.round((now - t) / 1000));
  if (s < 45) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  return `${Math.round(s / 3600)} h ago`;
}

/** The scores hour for right now: 18..26 (before 6 PM counts as 6 PM, after 2 AM as 2 AM). Same rule as the backend. */
export function currentScoreHour(now = new Date()): number {
  const h = Number(now.toLocaleString("en-GB", { hour: "2-digit", hour12: false, timeZone: "Asia/Kolkata" })) % 24;
  return h < 6 ? Math.min(26, h + 24) : Math.max(18, h);
}

/** "Kamla Devi (Dadi)" -> "Kamla". */
export function firstName(name: string): string {
  return name.replace(/\([^)]*\)/g, "").trim().split(/\s+/)[0] ?? name;
}

/** The guest token inside a scanned QR: the page URL ".../g/<token>", or the bare token. */
export function tokenFromScan(text: string): string | null {
  const value = text.trim();
  const fromUrl = /\/g\/([A-Za-z0-9_-]{8,64})(?:[/?#]|$)/.exec(value);
  if (fromUrl) return fromUrl[1];
  return /^[A-Za-z0-9_-]{16,64}$/.test(value) ? value : null;
}
