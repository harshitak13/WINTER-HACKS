// STAND-IN written by Person D so the app builds and the live pages work.
// Person A owns this file (branch venue/editor-ui) and replaces it; the hook names and
// query keys below are the ones in A's brief and contract 11.2, so nothing else has to change.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { Event, Ride, Scores, Venue } from "@/types";

export interface VenueTemplateSummary {
  id: string;
  name: string;
  type: Venue["type"];
  tables: number;
}

export function useVenueTemplates() {
  return useQuery({
    queryKey: ["venueTemplates"],
    queryFn: async () => (await api.get<{ templates: VenueTemplateSummary[] }>("/venue-templates")).templates,
    staleTime: Infinity,
  });
}

export function useEvents() {
  return useQuery({
    queryKey: ["events"],
    queryFn: async () => (await api.get<{ events: Event[] }>("/events")).events,
  });
}

export function useEvent(eventId: string) {
  return useQuery({
    queryKey: ["event", eventId],
    queryFn: () => api.get<Event>(`/events/${eventId}`),
    enabled: !!eventId,
  });
}

export interface NewEvent {
  name: string;
  date: string;
  templateId: string;
  dinnerStart?: string;
  dinnerEnd?: string;
}

export function useCreateEvent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: NewEvent) => api.post<Event>("/events", input),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["events"] }),
  });
}

export function useSaveVenue(eventId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (venue: Venue) => api.put<Event>(`/events/${eventId}/venue`, venue),
    onSuccess: (event) => {
      qc.setQueryData(["event", eventId], event);
      return qc.invalidateQueries({ queryKey: ["scores", eventId] }); // a moved heater changes every score
    },
  });
}

/** hour: 18..26 (24 = midnight, 26 = 2 AM). */
export function useScores(eventId: string, hour: number) {
  return useQuery({
    queryKey: ["scores", eventId, hour],
    queryFn: () => api.get<Scores>(`/events/${eventId}/scores?hour=${hour}`),
    enabled: !!eventId,
    staleTime: 5 * 60 * 1000,
  });
}

export function useRides(eventId: string) {
  return useQuery({
    queryKey: ["rides", eventId],
    queryFn: () => api.get<{ rides: Ride[]; advice: string[] }>(`/events/${eventId}/rides`),
    enabled: !!eventId,
    staleTime: 60 * 1000,
    retry: false,
  });
}
