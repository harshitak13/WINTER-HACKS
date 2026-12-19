import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { Alert, Swap } from "@/types";

/** Every alert, newest first, including resolved ones (check `status`). */
export function useAlerts(eventId: string) {
  return useQuery({
    queryKey: ["alerts", eventId],
    queryFn: async () => (await api.get<{ alerts: Alert[] }>(`/events/${eventId}/alerts`)).alerts,
    enabled: !!eventId,
    refetchInterval: 5000,
  });
}

/** `swap` in the answer = waiting for guest b's yes. `executionArn` = a re-plan has started. */
export function useApplyFix(eventId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ tableId, fixId }: { tableId: string; fixId: string }) =>
      api.post<{ ok: true; swap?: Swap; executionArn?: string }>(`/events/${eventId}/alerts/${tableId}/apply`, { fixId }),
    onSettled: () => {
      // A heater move changes the venue and the scores; a re-plan changes the plan.
      for (const key of ["alerts", "event", "scores", "plan"]) void qc.invalidateQueries({ queryKey: [key, eventId] });
    },
  });
}

/** Guest page. Fails with ApiError 409 when somebody else was faster. */
export function useAcceptOffer() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ offerId, token }: { offerId: string; token: string }) =>
      api.post<{ ok: true; tableId: string }>(`/offers/${offerId}/accept`, { token }, { public: true }),
    onSettled: (_data, _error, { token }) => qc.invalidateQueries({ queryKey: ["guestView", token] }),
  });
}

/** Guest page: the guest who was asked to swap answers. */
export function useSwapReply() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ swapId, token, yes }: { swapId: string; token: string; yes: boolean }) =>
      api.post<{ state: Swap["state"] }>(`/swaps/${swapId}/reply`, { token, yes }, { public: true }),
    onSettled: (_data, _error, { token }) => qc.invalidateQueries({ queryKey: ["guestView", token] }),
  });
}
