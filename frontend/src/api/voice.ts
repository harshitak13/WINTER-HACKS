import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { Venue, VoiceQuery } from "@/types";

/** VoiceQuery plus what the kiosk's mini-map needs (the kiosk has no login, so it can't load the event). */
export type VoiceResult = VoiceQuery & { tableId?: string | null; venue?: Venue };

interface StartedVoice {
  voiceId: string;
  uploadUrl: string;
  contentType: string;
}

const FINISHED: VoiceQuery["status"][] = ["done", "ask_which", "failed"];

/** Creates the voice query and uploads the recording. Resolves to the voice id. */
export function useStartVoice() {
  return useMutation({
    mutationFn: async (input: { eventId: string; recording: Blob; previousVoiceId?: string }) => {
      const started = await api.post<StartedVoice>(
        "/voice",
        { eventId: input.eventId, previousVoiceId: input.previousVoiceId },
        { public: true },
      );
      if (!started.uploadUrl.startsWith("mock:")) {
        // The content type is part of the signature, so it must match exactly.
        const res = await fetch(started.uploadUrl, {
          method: "PUT",
          headers: { "Content-Type": started.contentType },
          body: input.recording,
        });
        if (!res.ok) throw new Error(`upload failed (${res.status})`);
      }
      return started.voiceId;
    },
  });
}

export function useVoice(id: string | null) {
  return useQuery({
    queryKey: ["voice", id],
    queryFn: () => api.get<VoiceResult>(`/voice/${id}`, { public: true }),
    enabled: !!id,
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status && FINISHED.includes(status) ? false : 1000;
    },
    refetchOnWindowFocus: false, // a refetch would return a new audio URL
    staleTime: Infinity,
  });
}

export function useChooseVoice(id: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (guestId: string) => api.post<VoiceResult>(`/voice/${id}/choose`, { guestId }, { public: true }),
    onSuccess: (answer) => qc.setQueryData(["voice", id], answer),
  });
}
