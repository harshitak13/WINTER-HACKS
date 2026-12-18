import { useCallback, useEffect, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { useChooseVoice, useStartVoice, useVoice } from "@/api/voice";
import { MiniMap } from "@/components/floorplan/MiniMap";

const MIME = "audio/webm;codecs=opus";
const MAX_RECORDING_MS = 8000;
const MIN_RECORDING_MS = 700;
const GIVE_UP_MS = 80_000;
const FORGET_GUEST_MS = 60_000;

type Phase = "idle" | "welcome" | "recording" | "working" | "answer" | "problem";
interface Line { hi: string; en: string }

const LINES = {
  ready: { hi: "बटन दबाइए और बोलिए", en: "Tap the button and speak" },
  welcome: { hi: "नमस्ते!", en: "Listen, then tap the button again" },
  recording: { hi: "सुन रही हूँ… बोलिए", en: "Listening… tap again when you're done" },
  working: { hi: "एक सेकंड, देख रही हूँ…", en: "One second, looking it up…" },
  noMic: { hi: "माइक नहीं चल रहा। कृपया कोऑर्डिनेटर को बुलाइए।", en: "The microphone isn't available. Allow it in the browser, or ask a coordinator." },
  noWebm: { hi: "इस डिवाइस पर आवाज़ नहीं चलेगी।", en: "This browser can't record. Please use Chrome or Edge." },
  tooShort: { hi: "बटन दबाइए, फिर बोलिए", en: "That was too short. Tap, speak, then tap again." },
  failed: { hi: "माफ़ कीजिए, कुछ गड़बड़ हो गई। फिर से बोलिए।", en: "Something went wrong. Please try again." },
} satisfies Record<string, Line>;

/** Records up to 8 s of audio and reports the live level (0..1). */
function useRecorder(onDone: (recording: Blob, ms: number) => void) {
  const [level, setLevel] = useState(0);
  const stopRef = useRef<(() => void) | null>(null);
  const doneRef = useRef(onDone);
  doneRef.current = onDone;

  const start = useCallback(async () => {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    const recorder = new MediaRecorder(stream, { mimeType: MIME });
    const chunks: Blob[] = [];
    const audio = new AudioContext();
    const analyser = audio.createAnalyser();
    analyser.fftSize = 512;
    audio.createMediaStreamSource(stream).connect(analyser);
    const samples = new Uint8Array(analyser.fftSize);
    let frame = 0;
    const tick = () => {
      analyser.getByteTimeDomainData(samples);
      const peak = samples.reduce((m, v) => Math.max(m, Math.abs(v - 128)), 0);
      setLevel(Math.min(1, peak / 64));
      frame = requestAnimationFrame(tick);
    };
    const startedAt = Date.now();
    recorder.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
    recorder.onstop = () => {
      cancelAnimationFrame(frame);
      stream.getTracks().forEach((t) => t.stop());
      void audio.close();
      setLevel(0);
      stopRef.current = null;
      doneRef.current(new Blob(chunks, { type: "audio/webm" }), Date.now() - startedAt);
    };
    const timer = setTimeout(() => stopRef.current?.(), MAX_RECORDING_MS);
    stopRef.current = () => {
      clearTimeout(timer);
      if (recorder.state !== "inactive") recorder.stop();
    };
    recorder.start();
    tick();
  }, []);

  const stop = useCallback(() => stopRef.current?.(), []);
  return { start, stop, level };
}

export default function Kiosk() {
  const { eventId = "" } = useParams();
  const [phase, setPhase] = useState<Phase>("idle");
  const [problem, setProblem] = useState<Line>(LINES.failed);
  const [voiceId, setVoiceId] = useState<string | null>(null);
  // Lets "bahut thand hai" work right after "mera table kahan hai" without repeating the name.
  const [previousVoiceId, setPreviousVoiceId] = useState<string>();
  const welcomed = useRef(false);
  const alive = useRef(true);
  const player = useRef<HTMLAudioElement | null>(null);

  const startVoice = useStartVoice();
  const voice = useVoice(voiceId);
  const choose = useChooseVoice(voiceId);

  /** One shared <audio>, so a new clip always replaces the old one. Resolves when it ends; rejects if it can't play. */
  const play = useCallback((url: string) => {
    const audio = (player.current ??= new Audio());
    return new Promise<void>((resolve, reject) => {
      audio.onended = () => resolve();
      audio.onerror = () => reject(new Error("audio not available"));
      audio.src = url;
      audio.play().catch(reject);
    });
  }, []);
  const silence = () => player.current?.pause();

  const fail = useCallback((line: Line) => {
    setProblem(line);
    setPhase("problem");
  }, []);

  const recorder = useRecorder((recording, ms) => {
    if (!alive.current) return;
    if (ms < MIN_RECORDING_MS) return fail(LINES.tooShort);
    setPhase("working");
    play("/audio/filler_hi.mp3").catch(() => undefined);
    startVoice.mutate({ eventId, recording, previousVoiceId }, { onSuccess: setVoiceId, onError: () => fail(LINES.failed) });
  });
  const stopRecording = recorder.stop;
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
      stopRecording();
      player.current?.pause();
    };
  }, [stopRecording]);

  const record = async () => {
    if (typeof MediaRecorder === "undefined" || !MediaRecorder.isTypeSupported(MIME)) return fail(LINES.noWebm);
    silence();
    setVoiceId(null);
    setPhase("recording");
    try {
      await recorder.start();
    } catch {
      fail(LINES.noMic);
    }
  };

  const tap = async () => {
    if (phase === "recording") return recorder.stop();
    if (!welcomed.current) {
      welcomed.current = true;
      setPhase("welcome");
      try {
        await play("/audio/welcome_hi.mp3");
        if (alive.current) setPhase("idle");
        return;
      } catch {
        // No welcome clip: go straight to recording.
      }
    }
    await record();
  };

  const reset = useCallback(() => {
    player.current?.pause();
    setVoiceId(null);
    setPreviousVoiceId(undefined);
    setPhase("idle");
  }, []);

  // Show and speak the answer. The audio URL changes after the guest picks who they are.
  const answer = voice.data;
  const finished = answer && ["done", "ask_which", "failed"].includes(answer.status);
  useEffect(() => {
    if (!finished) return;
    setPhase("answer");
    if (answer.guestId) setPreviousVoiceId(answer.id);
    if (answer.audioUrl) play(answer.audioUrl).catch(() => undefined);
    else player.current?.pause();
  }, [finished, answer?.id, answer?.status, answer?.audioUrl]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (phase !== "working") return;
    const t = setTimeout(() => { setVoiceId(null); fail(LINES.failed); }, GIVE_UP_MS);
    return () => clearTimeout(t);
  }, [phase, fail]);

  // The next person in the queue must not be taken for the last one.
  useEffect(() => {
    if (phase !== "answer" && phase !== "problem") return;
    const t = setTimeout(reset, FORGET_GUEST_MS);
    return () => clearTimeout(t);
  }, [phase, answer?.status, reset]);

  const line: Line =
    phase === "problem" ? problem
    : phase === "answer" && answer ? { hi: answer.answerTextHi ?? LINES.failed.hi, en: answer.answerText ?? LINES.failed.en }
    : phase === "answer" || phase === "idle" ? LINES.ready
    : LINES[phase];
  const busy = phase === "working" || phase === "welcome";
  const asking = phase === "answer" && answer?.status === "ask_which";
  const map = phase === "answer" && answer?.status === "done" && answer.intent === "table" && answer.venue && answer.tableId
    ? { venue: answer.venue, tableId: answer.tableId } : null;

  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-6 bg-cream p-6 text-center text-gray-900">
      <p className="text-2xl font-bold text-maroon">🪔 Shaadi Sorted</p>
      <div className={`flex w-full max-w-6xl flex-col items-center justify-center gap-8 ${map ? "landscape:flex-row" : ""}`}>
        <div className="flex flex-1 flex-col items-center gap-6">
          <div role="status" aria-live="polite">
            <p lang="hi" className="text-4xl font-bold leading-snug md:text-6xl md:leading-tight">{line.hi}</p>
            <p className="mt-3 text-lg text-gray-700 md:text-xl">{line.en}</p>
          </div>

          {asking ? (
            <div className="flex w-full flex-col gap-4 md:flex-row md:justify-center">
              {answer.candidates?.map((c) => (
                <button key={c.guestId} type="button" disabled={choose.isPending}
                  onClick={() => choose.mutate(c.guestId, { onError: () => fail(LINES.failed) })}
                  className="min-h-28 rounded-3xl bg-maroon px-8 py-5 text-white shadow-lg disabled:opacity-50">
                  <span className="block text-3xl font-bold">{c.name}</span>
                  <span className="mt-1 block text-xl">{c.hint}</span>
                </button>
              ))}
            </div>
          ) : (
            <button type="button" onClick={tap} disabled={busy}
              aria-label={phase === "recording" ? "Stop recording" : "Tap to speak"}
              style={{ boxShadow: phase === "recording" ? `0 0 0 ${12 + recorder.level * 48}px rgba(242,165,65,0.45)` : undefined }}
              className={`flex items-center justify-center rounded-full text-white shadow-2xl transition-shadow duration-100 ${map ? "h-36 w-36 text-6xl" : "h-56 w-56 text-8xl md:h-72 md:w-72 md:text-9xl"} ${phase === "recording" ? "bg-red-700" : "bg-maroon"} ${busy ? "animate-pulse opacity-70" : ""}`}>
              <span aria-hidden>{phase === "recording" ? "⏹" : phase === "working" ? "⏳" : "🎤"}</span>
            </button>
          )}

          {phase === "answer" && !asking && <p className="text-lg text-gray-700"><span lang="hi">और कुछ पूछना है? बटन दबाइए</span> · Tap to ask something else</p>}
          {(phase === "answer" || phase === "problem") && (
            <button type="button" onClick={reset} className="min-h-14 rounded-2xl border-2 border-maroon px-8 py-3 text-2xl font-semibold text-maroon">
              <span lang="hi">फिर से पूछिए</span> <span className="text-base">Start again</span>
            </button>
          )}
        </div>
        {map && <div className="w-full max-w-xl flex-1"><MiniMap venue={map.venue} tableId={map.tableId} /></div>}
      </div>
    </main>
  );
}
