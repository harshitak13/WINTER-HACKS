// Mock handlers for every Person B endpoint, backed by the sample wedding.
// Handlers receive { params, body } (see registerMock in ./index).
import sample from "@data/sample_event.json";
import { registerMock } from "./index";
import type { Guest, Rule, Venue } from "@/types";

const sampleGuests = sample.guests as unknown as Guest[];
const sampleRules = sample.rules as unknown as Rule[];
const venue = sample.event.venue as unknown as Venue;

let guests: Guest[] = structuredClone(sampleGuests);
let rules: Rule[] = structuredClone(sampleRules);

interface Ctx {
  params: Record<string, string>;
  body: unknown;
}

const nextId = (prefix: string, ids: string[], width: number) => {
  const max = Math.max(0, ...ids.map((i) => Number(i.slice(1)) || 0));
  return (n: number) => `${prefix}${String(max + 1 + n).padStart(width, "0")}`;
};

// ---------- guests ----------
registerMock("GET", "/events/{e}/guests", () => ({ guests }));

registerMock("POST", "/events/{e}/guests:bulk", ({ params, body }: Ctx) => {
  const id = nextId("g", guests.map((g) => g.id), 3);
  const added = (body as { guests: Partial<Guest>[] }).guests.map((p, i): Guest => {
    const age = p.age ?? 35;
    return {
      ...sampleGuests[0], needs: [], knows: [], singlesOptIn: false, vipLock: false, hasCar: false, email: null,
      gender: "o", side: "bride", leaving: "after_dinner", expectedArrival: "19:45", homeArea: null, homeLatLng: null,
      lang: "en", familyId: `guest-${i + 1}`, name: "Guest", nameHi: p.name ?? "Guest", ...p,
      age, traits: { city: null, work: null, college: null, ...p.traits, ageBand: age > 65 ? "66+" : "26-35" },
      id: id(i), token: crypto.randomUUID().replace(/-/g, "").slice(0, 22), eventId: params.e,
      tableId: null, status: "expected", rsvp: "yes",
    };
  });
  guests = [...guests, ...added];
  return { guests: added };
});

registerMock("PATCH", "/events/{e}/guests/{g}", ({ params, body }: Ctx) => {
  guests = guests.map((g) => (g.id === params.g ? { ...g, ...(body as Partial<Guest>) } : g));
  return guests.find((g) => g.id === params.g);
});

registerMock("DELETE", "/events/{e}/guests/{g}", ({ params }: Ctx) => {
  guests = guests.filter((g) => g.id !== params.g);
  return { ok: true };
});

registerMock("POST", "/events/{e}/guests:load-sample", () => {
  guests = structuredClone(sampleGuests);
  rules = structuredClone(sampleRules);
  return { guests: guests.length, rules: rules.length };
});

registerMock("POST", "/events/{e}/guests:clean", () => ({
  guests: [
    { name: "Sharma ji", familyId: "sharma-90", side: "bride", age: 50, gender: "m", needs: [] },
    { name: "Sharma ji's family member 1", familyId: "sharma-90", side: "bride", needs: [] },
    { name: "Sharma ji's family member 2", familyId: "sharma-90", side: "bride", needs: [] },
    { name: "Dadi", familyId: "sharma-90", side: "bride", age: 75, gender: "f", needs: ["wheelchair"] },
    { name: "Rohit", familyId: "rohit-90", side: "groom", age: 28, gender: "m", needs: [] },
  ],
  warnings: [
    "Two members of Sharma ji's family have placeholder names.",
    "Ages of Sharma ji, Dadi and Rohit are estimates.",
  ],
}));

// ---------- rules ----------
registerMock("GET", "/events/{e}/rules", () => ({ rules }));

registerMock("PUT", "/events/{e}/rules", ({ body }: Ctx) => {
  rules = (body as { rules: Rule[] }).rules;
  return { rules };
});

registerMock("POST", "/events/{e}/rules:parse", ({ body }: Ctx) => {
  const text = (body as { text: string }).text;
  const id = nextId("r", rules.map((r) => r.id), 2);
  const parsed: Rule[] = [
    { id: id(0), kind: "apart", guests: ["g010", "g011"], hard: true, outOfSight: true, weight: 10, source: text, confidence: 0.97 },
    { id: id(1), kind: "prefer_near", guests: ["g001"], feature: "STG", hard: false, weight: 5, source: text, confidence: 0.92 },
    { id: id(2), kind: "same_table", guests: ["g030", "g050"], hard: false, weight: 5, source: text, confidence: 0.45 },
  ];
  return { rules: parsed, unmatchedNames: ["Chintu"] };
});

// ---------- voice ----------
const voicePolls = new Map<string, number>();

registerMock("POST", "/voice", () => {
  const voiceId = `v${Math.random().toString(36).slice(2, 12).padEnd(10, "0")}`;
  voicePolls.set(voiceId, 0);
  return { voiceId, uploadUrl: "mock:upload", contentType: "audio/webm" };
});

const dadiAnswer = (id: string, eventId: string) => ({
  id, eventId, status: "done", intent: "table", guestId: "g001", tableId: "T07", venue,
  transcript: "मैं कमला मेरा टेबल कहां है",
  answerText: "Kamla ji, aapka table 7 hai, dance floor ke paas, stage ke right mein.",
  answerTextHi: "कमला जी, आपका टेबल सात है, डांस फ्लोर के पास, स्टेज के दाईं ओर।",
});

registerMock("GET", "/voice/{id}", ({ params }: Ctx) => {
  const n = (voicePolls.get(params.id) ?? 0) + 1;
  voicePolls.set(params.id, n);
  const base = { id: params.id, eventId: sample.event.id };
  if (n === 1) return { ...base, status: "transcribing" };
  if (n === 2) return { ...base, status: "thinking" };
  // Every second question shows the "which one are you?" screen.
  if (voicePolls.size % 2 === 0) {
    return {
      ...base, status: "ask_which", intent: "table",
      answerText: "Aap kaun hain? Kamla Devi ya Shanti Verma?", answerTextHi: "आप कौन हैं? कमला देवी या शांति वर्मा?",
      candidates: [
        { guestId: "g001", name: "Kamla Devi (Dadi)", hint: "Sharma family, 78 saal" },
        { guestId: "g002", name: "Shanti Verma (Nani)", hint: "Verma family, 81 saal" },
      ],
    };
  }
  return dadiAnswer(params.id, sample.event.id);
});

registerMock("POST", "/voice/{id}/choose", ({ params }: Ctx) => dadiAnswer(params.id, sample.event.id));
