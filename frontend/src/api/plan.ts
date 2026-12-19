import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, api } from "@/api/client";
import type { Guest, Plan, Venue } from "@/types";

/** `extraChairs` (tableId -> chairs to add) is only filled when there are more guests than seats. */
export type SeatingPlan = Plan & { extraChairs?: Record<string, number> };

interface Started {
  executionArn: string;
  planVersion: number;
}

const SOLVE_LIMIT_S = 180;
const EXPLAIN_WINDOW_S = 90;

function ageSeconds(plan: Plan): number {
  const made = Date.parse(plan.createdAt);
  return Number.isNaN(made) ? Infinity : (Date.now() - made) / 1000;
}

/** Still being made. A plan that has been "solving" for minutes has died. */
export function isSolving(plan: Plan | null | undefined): boolean {
  return plan?.status === "solving" && ageSeconds(plan) < SOLVE_LIMIT_S;
}

/** Seats are ready, but the personal explanations are still being written. */
export function isExplaining(plan: Plan | null | undefined): boolean {
  if (plan?.status !== "done" || ageSeconds(plan) > EXPLAIN_WINDOW_S) return false;
  return plan.mode === "full" ? Object.keys(plan.explanations).length === 0 : plan.moved.some((g) => !plan.explanations[g]);
}

async function fetchPlan(eventId: string, version?: number): Promise<SeatingPlan | null> {
  try {
    return await api.get<SeatingPlan | null>(`/events/${eventId}/plan${version ? `?version=${version}` : ""}`);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) return null; // no plan yet is not an error
    throw err;
  }
}

/** The latest plan (or one version). null = no plan yet. Polls while the plan is being made. */
export function usePlan(eventId: string, version?: number) {
  return useQuery({
    queryKey: version ? ["plan", eventId, version] : ["plan", eventId],
    queryFn: () => fetchPlan(eventId, version),
    enabled: !!eventId,
    refetchInterval: ({ state }) => {
      if (isSolving(state.data)) return 2000;
      // Explanations arrive in batches after the seats.
      return state.data?.status === "done" && ageSeconds(state.data) < EXPLAIN_WINDOW_S ? 5000 : false;
    },
  });
}

/** The newest finished plan older than `before`: shown while solving, and where the "moved" arrows start. */
export function usePreviousPlan(eventId: string, before: number | undefined) {
  return useQuery({
    queryKey: ["plan", eventId, "before", before],
    queryFn: async () => {
      for (let v = (before ?? 0) - 1; v > 0; v--) {
        const plan = await fetchPlan(eventId, v);
        if (plan?.status === "done") return plan;
      }
      return null;
    },
    enabled: !!eventId && !!before && before > 1,
    staleTime: Infinity,
  });
}

function useStartPlan<T>(eventId: string, send: (input: T) => Promise<Started>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: send,
    onSettled: () => qc.invalidateQueries({ queryKey: ["plan", eventId], exact: true }),
  });
}

export function useSolve(eventId: string) {
  return useStartPlan<void>(eventId, () => api.post<Started>(`/events/${eventId}/solve`, {}));
}

/** Arrived guests and VIPs keep their seats. */
export function useReplan(eventId: string) {
  return useStartPlan<string>(eventId, (reason) => api.post<Started>(`/events/${eventId}/replan`, { reason }));
}

/** Adds late guests, then re-plans. */
export function useRsvp(eventId: string) {
  return useStartPlan<Partial<Guest>[]>(eventId, (guests) => api.post<Started>(`/events/${eventId}/rsvp`, { guests }));
}

// ---------- the crossed-out "without a plan" number ----------
const NOT_A_WORKPLACE = new Set(["", "student", "retired", "homemaker", "none"]);
const norm = (v: string | null) => (v ?? "").trim().toLowerCase();

function alike(a: Guest, b: Guest): boolean {
  const [work, college, city] = [norm(a.traits.work), norm(a.traits.college), norm(a.traits.city)];
  return (
    (!NOT_A_WORKPLACE.has(work) && work === norm(b.traits.work)) ||
    (college !== "" && college === norm(b.traits.college)) ||
    (city !== "" && city !== "jaipur" && city === norm(b.traits.city)) ||
    (a.side === b.side && a.traits.ageBand === b.traits.ageBand)
  );
}

/**
 * Guests who would know nobody if chairs were handed out at random: the average of 20 fixed shuffles.
 * Nobody at the table from their family, fewer than 2 people they know, and nobody with
 * something in common (the solver's "nobody alone" rule).
 */
export function randomKnowsNobody(guests: Guest[], venue: Venue): number {
  const coming = guests.filter((g) => g.rsvp !== "no");
  const chairs = venue.tables.filter((t) => !t.buffer).map((t) => t.seats);
  if (!coming.length || !chairs.length) return 0;

  let seed = 7;
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const rounds = 20;
  let alone = 0;
  for (let r = 0; r < rounds; r++) {
    const order = [...coming];
    for (let i = order.length - 1; i > 0; i--) {
      const j = Math.floor(random() * (i + 1));
      [order[i], order[j]] = [order[j], order[i]];
    }
    for (let i = 0, t = 0; i < order.length; t++) {
      const table = order.slice(i, (i += Math.max(1, chairs[t % chairs.length])));
      for (const g of table) {
        const others = table.filter((o) => o !== g);
        const known = others.filter((o) => g.knows.includes(o.id) || o.knows.includes(g.id)).length;
        if (known < 2 && !others.some((o) => o.familyId === g.familyId || alike(g, o))) alone++;
      }
    }
  }
  return Math.round(alone / rounds);
}
