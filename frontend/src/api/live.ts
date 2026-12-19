// React Query hooks for everything that happens on the wedding night (Person D).
// Alerts, offers and swaps are Person C's: see api/alerts.ts.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { Feedback, Guest, GuestView, Hold, Leaving, Offer, Prompt, Ride } from "@/types";

// ---------- shapes (the contract's, plus a few optional extras the backend adds) ----------
/** Every prompt also comes in Hindi and Telugu. */
export type LivePrompt = Prompt & { textHi?: string; textTe?: string };

/** A guest only gets first names of the people in their car. */
export type GuestRide = Ride & { companions?: string[]; driverName?: string | null };

export type HoldProgress = Pick<Hold, "state" | "until" | "etaMin" | "attempt"> & { fogExtended?: boolean };

export type LiveGuestView = Omit<GuestView, "ride" | "prompts"> & {
  ride: GuestRide | null;
  prompts: LivePrompt[];
  /** How the "Are you coming?" question is going, if there is one. */
  hold?: HoldProgress | null;
};

export interface CheckinResult {
  guest: Guest;
  /** Set when the guest's own seat was gone and they got a backup seat. */
  seatChanged: { tableId: string } | null;
  table?: { id: string; landmark: string } | null;
}

export interface Checkins {
  arrived: number;
  expected: number;
  recent: { guestId: string; name: string; at: string }[];
}

/** What the coordinator sees of a hold (never the task token). */
export type LiveHold = Omit<Hold, "taskToken"> & { fogExtended?: boolean; backupTableId?: string };

export interface Holds {
  holds: LiveHold[];
  offers: Offer[];
}

// ---------- guest page ----------
export function useGuestView(token: string) {
  return useQuery({
    queryKey: ["guestView", token],
    queryFn: () => api.get<LiveGuestView>(`/g/${encodeURIComponent(token)}`, { public: true }),
    enabled: !!token,
    refetchInterval: 10_000, // prompts ("Are you coming?", "a warm seat is free") appear by themselves
    refetchIntervalInBackground: false,
  });
}

export function usePatchGuestSelf(token: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (changes: { leaving?: Leaving; expectedArrival?: string }) =>
      api.patch<LiveGuestView>(`/g/${encodeURIComponent(token)}`, changes, { public: true }),
    onSuccess: (view) => qc.setQueryData(["guestView", token], view),
  });
}

export function useHoldReply(token: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (reply: { coming: boolean; etaMin?: number }) =>
      api.post<{ state: Hold["state"] }>(`/hold/${encodeURIComponent(token)}/reply`, reply, { public: true }),
    // Not returned: the banner should close as soon as the answer is in, not after the page has refreshed.
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ["guestView", token] });
    },
  });
}

// ---------- gate check-in ----------
function refreshNight(qc: ReturnType<typeof useQueryClient>, eventId: string) {
  for (const key of ["checkins", "guests", "holds", "plan"]) void qc.invalidateQueries({ queryKey: [key, eventId] });
}

export function useCheckin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (token: string) => api.post<CheckinResult>("/checkin", { token }, { public: true }),
    onSuccess: ({ guest }) => refreshNight(qc, guest.eventId),
  });
}

export function useCheckins(eventId: string) {
  return useQuery({
    queryKey: ["checkins", eventId],
    queryFn: () => api.get<Checkins>(`/events/${eventId}/checkins`),
    enabled: !!eventId,
    refetchInterval: 5000,
  });
}

/** Demo: everyone arrives except a few late guests (by default the Sharma family and four others). */
export function useSimulateArrivals(eventId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (exceptGuestIds?: string[]) =>
      api.post<{ arrived: number; late?: string[] }>(`/events/${eventId}/checkins:simulate`, exceptGuestIds ? { exceptGuestIds } : {}),
    onSuccess: () => refreshNight(qc, eventId),
  });
}

// ---------- seat holds ----------
export function useHolds(eventId: string) {
  return useQuery({
    queryKey: ["holds", eventId],
    queryFn: () => api.get<Holds>(`/events/${eventId}/holds`),
    enabled: !!eventId,
    refetchInterval: 5000,
  });
}

/** Starts "Are you coming?" for every late guest (in demo mode: everyone who has not arrived). */
export function useCheckNow(eventId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<{ started: number; late?: number }>(`/events/${eventId}/holds:check-now`, {}),
    onSuccess: () => refreshNight(qc, eventId),
  });
}

// ---------- table QR feedback ----------
const DEVICE_KEY = "kb-device";

/** A random id kept on this phone, so three phones on one Wi-Fi count as three reports. */
export function deviceId(): string {
  try {
    let id = localStorage.getItem(DEVICE_KEY);
    if (!id) {
      id = crypto.randomUUID().replace(/-/g, "");
      localStorage.setItem(DEVICE_KEY, id);
    }
    return id;
  } catch {
    return "nostorage" + Math.random().toString(36).slice(2, 12); // private browsing
  }
}

/** Fails with ApiError 429 when this phone already reported this table a moment ago. */
export function useSendFeedback() {
  return useMutation({
    mutationFn: ({ eventId, tableId, type, token }: { eventId: string; tableId: string; type: Feedback["type"]; token?: string }) =>
      api.post<{ ok: true }>(
        `/events/${eventId}/tables/${tableId}/feedback`,
        { type, device: deviceId(), ...(token ? { token } : {}) },
        { public: true },
      ),
  });
}
