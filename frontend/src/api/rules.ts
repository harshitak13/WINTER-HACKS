import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { Rule } from "@/types";

export function useRules(eventId: string) {
  return useQuery({
    queryKey: ["rules", eventId],
    queryFn: async () => (await api.get<{ rules: Rule[] }>(`/events/${eventId}/rules`)).rules,
    enabled: !!eventId,
  });
}

/** Hinglish text -> rules to confirm. Nothing is saved. */
export function useParseRules(eventId: string) {
  return useMutation({
    mutationFn: (text: string) =>
      api.post<{ rules: Rule[]; unmatchedNames: string[] }>(`/events/${eventId}/rules:parse`, { text }),
  });
}

/** Saves the whole list (replaces what was there). */
export function useSaveRules(eventId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (rules: Rule[]) =>
      (await api.put<{ rules: Rule[] }>(`/events/${eventId}/rules`, { rules })).rules,
    onSuccess: (saved) => qc.setQueryData(["rules", eventId], saved),
  });
}
