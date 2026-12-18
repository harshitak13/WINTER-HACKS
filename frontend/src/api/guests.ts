import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { QueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { Guest, Leaving, Need } from "@/types";

// ---------- labels shared by B's pages ----------
export const NEEDS: { id: Need; label: string; icon: string }[] = [
  { id: "wheelchair", label: "Wheelchair", icon: "♿" },
  { id: "elderly_frail", label: "Frail elder", icon: "🧓" },
  { id: "hearing", label: "Hard of hearing", icon: "🦻" },
  { id: "asthma", label: "Asthma", icon: "🫁" },
  { id: "pregnant", label: "Pregnant", icon: "🤰" },
  { id: "infant", label: "Infant", icon: "👶" },
  { id: "diet_jain", label: "Jain food", icon: "🥗" },
  { id: "diet_kids", label: "Kids' food", icon: "🍟" },
];

export const LEAVING_OPTIONS: { id: string; label: string }[] = [
  { id: "after_dinner", label: "After dinner" },
  { id: "after_pheras", label: "After pheras" },
  { id: "all_night", label: "All night" },
];

export function leavingLabel(leaving: Leaving): string {
  return LEAVING_OPTIONS.find((o) => o.id === leaving)?.label ?? leaving;
}

// ---------- hooks ----------
/** A change to a guest can raise event.pendingChanges, so refresh the event too. */
function refreshEvent(qc: QueryClient, eventId: string) {
  void qc.invalidateQueries({ queryKey: ["event", eventId] });
}

export function useGuests(eventId: string) {
  return useQuery({
    queryKey: ["guests", eventId],
    queryFn: async () => (await api.get<{ guests: Guest[] }>(`/events/${eventId}/guests`)).guests,
    enabled: !!eventId,
  });
}

export function useBulkAddGuests(eventId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (guests: Partial<Guest>[]) =>
      (await api.post<{ guests: Guest[] }>(`/events/${eventId}/guests:bulk`, { guests })).guests,
    onSuccess: () => {
      refreshEvent(qc, eventId);
      return qc.invalidateQueries({ queryKey: ["guests", eventId] });
    },
  });
}

export function usePatchGuest(eventId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, changes }: { id: string; changes: Partial<Guest> }) =>
      api.patch<Guest>(`/events/${eventId}/guests/${id}`, changes),
    onSuccess: (saved) => {
      qc.setQueryData<Guest[]>(["guests", eventId], (old) => old?.map((g) => (g.id === saved.id ? saved : g)));
      refreshEvent(qc, eventId);
    },
  });
}

export function useDeleteGuest(eventId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.del<{ ok: true }>(`/events/${eventId}/guests/${id}`),
    onSuccess: (_, id) => {
      qc.setQueryData<Guest[]>(["guests", eventId], (old) => old?.filter((g) => g.id !== id));
      refreshEvent(qc, eventId);
    },
  });
}

/** Messy text -> rows to review. Nothing is saved. */
export function useCleanGuests(eventId: string) {
  return useMutation({
    mutationFn: (text: string) =>
      api.post<{ guests: Partial<Guest>[]; warnings: string[] }>(`/events/${eventId}/guests:clean`, { text }),
  });
}

/** Replaces this wedding's guests and rules with the 400-guest sample. */
export function useLoadSample(eventId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<{ guests: number; rules: number }>(`/events/${eventId}/guests:load-sample`, {}),
    onSuccess: () => {
      refreshEvent(qc, eventId);
      void qc.invalidateQueries({ queryKey: ["rules", eventId] });
      return qc.invalidateQueries({ queryKey: ["guests", eventId] });
    },
  });
}
