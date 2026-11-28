/*
 * Voice input: English uses browser speech recognition; Filipino, Bisaya and mixed speech
 * use the server's multilingual transcription endpoint. Audio is not saved by this app.
 * Transcribed text stays in the composer for review and is never sent automatically.
 */
import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";

const Recognition = typeof window !== "undefined"
  ? window.SpeechRecognition || window.webkitSpeechRecognition : null;

export const voiceSupported = () => Boolean(Recognition ||
  (typeof navigator !== "undefined" && navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== "undefined"));

const VOICE_LANGUAGES = [
  ["mixed", "Auto / mixed"],
  ["en", "English"], ["fil", "Filipino"], ["ceb", "Bisaya"],
  ["taglish", "Taglish"], ["bislish", "Bislish"],
];

const ERRORS = {
  "not-allowed": "Microphone access is blocked. Allow the microphone in your browser settings, or type instead.",
  "service-not-allowed": "Microphone access is blocked. Allow the microphone in your browser settings, or type instead.",
  "audio-capture": "No microphone was found.",
  "network": "Voice input needs an internet connection.",
  "language-not-supported": "English voice recognition is not supported here. Choose another voice language and try again.",
};

export function useVoice(value, onChange, onListeningChange, language) {
  const [listening, setListening] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [error, setError] = useState("");
  const [elapsed, setElapsed] = useState(0);
  const speech = useRef(null);
  const recorder = useRef(null);
  const stream = useRef(null);
  const silenceMonitor = useRef(null);
  const audioContext = useRef(null);
  const cancelled = useRef(false);
  const starting = useRef(false);
  const base = useRef("");
  const latest = useRef({ value, onChange, onListeningChange });
  latest.current = { value, onChange, onListeningChange };

  function stop() {
    if (speech.current) {
      const active = speech.current;
      try { active.stop(); }
      catch {
        if (speech.current === active) speech.current = null;
        setListening(false);
      }
      return;
    }
    if (recorder.current?.state === "recording") {
      try { recorder.current.stop(); }
      catch { setListening(false); }
    }
  }

  async function start() {
    if (!voiceSupported() || speech.current || recorder.current || starting.current || transcribing) return;
    setError("");
    setElapsed(0);
    base.current = latest.current.value ? latest.current.value.replace(/\s+$/, "") + " " : "";

    if (language === "en" && Recognition) {
      const recognition = new Recognition();
      recognition.lang = "en-PH";
      recognition.continuous = false;
      recognition.interimResults = true;
      recognition.onresult = (event) => {
        let transcript = "";
        for (let i = 0; i < event.results.length; i++) transcript += event.results[i][0].transcript;
        latest.current.onChange((base.current + transcript.trim()).slice(0, 2000));
      };
      recognition.onerror = (event) => {
        if (event.error !== "no-speech" && event.error !== "aborted") {
          setError(ERRORS[event.error] || "Voice input stopped. Please try again or type.");
        }
      };
      recognition.onend = () => {
        if (speech.current === recognition) speech.current = null;
        setListening(false);
      };
      try {
        speech.current = recognition;
        recognition.start();
        setListening(true);
      } catch {
        speech.current = null;
        setListening(false);
        setError("Could not start the microphone. Check microphone permission and try again.");
      }
      return;
    }

    starting.current = true;
    setListening(true);
    try {
      if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
        throw new Error("This browser cannot record voice. Please type your message instead.");
      }
      const microphone = await navigator.mediaDevices.getUserMedia({ audio: true });
      stream.current = microphone;
      const mimeType = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"]
        .find((type) => MediaRecorder.isTypeSupported?.(type));
      const media = new MediaRecorder(microphone, mimeType ? { mimeType } : undefined);
      const chunks = [];
      media.ondataavailable = (event) => { if (event.data?.size) chunks.push(event.data); };
      media.onerror = () => setError("Recording stopped unexpectedly. Please try again.");
      media.onstop = async () => {
        window.clearInterval(silenceMonitor.current);
        silenceMonitor.current = null;
        audioContext.current?.close().catch(() => {});
        audioContext.current = null;
        microphone.getTracks().forEach((track) => track.stop());
        if (stream.current === microphone) stream.current = null;
        if (recorder.current === media) recorder.current = null;
        setListening(false);
        if (cancelled.current) return;
        const blob = new Blob(chunks, { type: media.mimeType || "audio/webm" });
        if (!blob.size) return;
        setTranscribing(true);
        try {
          const extension = blob.type.includes("mp4") ? "m4a" : blob.type.includes("ogg") ? "ogg" : "webm";
          const form = new FormData();
          form.append("audio", blob, `voice.${extension}`);
          form.append("language", language);
          const result = await api("/api/voice/transcribe", { method: "POST", form });
          const transcript = String(result.text || "").trim();
          if (!cancelled.current && transcript) latest.current.onChange((base.current + transcript).slice(0, 2000));
          else if (!cancelled.current) setError("No speech was recognized. Please try again.");
        } catch (err) {
          if (!cancelled.current) setError(err.message || "Voice transcription failed. Please try again or type your message.");
        } finally {
          if (!cancelled.current) setTranscribing(false);
        }
      };
      recorder.current = media;
      const AudioContextClass = window.AudioContext || window.webkitAudioContext;
      if (AudioContextClass) {
        const context = new AudioContextClass();
        audioContext.current = context;
        context.resume().catch(() => {});
        const analyser = context.createAnalyser();
        analyser.fftSize = 512;
        const mutedOutput = context.createGain();
        mutedOutput.gain.value = 0;
        context.createMediaStreamSource(microphone).connect(analyser);
        analyser.connect(mutedOutput);
        mutedOutput.connect(context.destination);
        const samples = new Uint8Array(analyser.fftSize);
        const startedAt = Date.now();
        let heardSpeech = false;
        let lastSoundAt = startedAt;
        silenceMonitor.current = window.setInterval(() => {
          if (media.state !== "recording") return;
          analyser.getByteTimeDomainData(samples);
          let energy = 0;
          for (const sample of samples) energy += ((sample - 128) / 128) ** 2;
          const rms = Math.sqrt(energy / samples.length);
          if (rms > 0.035) {
            heardSpeech = true;
            lastSoundAt = Date.now();
          }
          const now = Date.now();
          if ((heardSpeech && now - lastSoundAt > 1700) || (!heardSpeech && now - startedAt > 8000)) {
            media.stop();
          }
        }, 180);
      }
      media.start(250);
    } catch (err) {
      window.clearInterval(silenceMonitor.current);
      silenceMonitor.current = null;
      audioContext.current?.close().catch(() => {});
      audioContext.current = null;
      if (recorder.current?.state === "recording") recorder.current.stop();
      stream.current?.getTracks().forEach((track) => track.stop());
      stream.current = null;
      recorder.current = null;
      setListening(false);
      setError(err.message || "Could not start the microphone. Check microphone permission and try again.");
    } finally {
      starting.current = false;
    }
  }

  useEffect(() => () => {
    cancelled.current = true;
    window.clearInterval(silenceMonitor.current);
    audioContext.current?.close().catch(() => {});
    if (speech.current) speech.current.abort();
    if (recorder.current?.state === "recording") recorder.current.stop();
    stream.current?.getTracks().forEach((track) => track.stop());
  }, []);
  useEffect(() => {
    if (!listening) return undefined;
    const timer = window.setInterval(() => setElapsed((seconds) => seconds + 1), 1000);
    return () => window.clearInterval(timer);
  }, [listening]);
  const active = listening || transcribing;
  useEffect(() => { latest.current.onListeningChange?.(active); }, [active]);
  return { supported: voiceSupported(), listening, transcribing, error, elapsed, active,
    toggle: () => (listening ? stop() : start()) };
}

export default function MicButton({ value, onChange, onListeningChange, disabled, compact }) {
  // Prefer Whisper's language detection so Tagalog, Cebuano/Bisaya, and
  // code-switching are not forced through the browser's English recognizer.
  const [language, setLanguage] = useState("mixed");
  const v = useVoice(value, onChange, onListeningChange, language);
  if (!v.supported) return null;
  const time = `${String(Math.floor(v.elapsed / 60)).padStart(2, "0")}:${String(v.elapsed % 60).padStart(2, "0")}`;
  return (
    <span className={"mic-wrap" + (compact ? " compact" : "") + (v.active ? " is-listening" : "")}>
      <select className="voice-lang" aria-label="Voice recognition language"
              title="Auto / mixed detects Tagalog, Bisaya, English, and code-switching. Audio is sent for transcription and is not saved by NEMSAI."
              value={language} disabled={disabled || v.active}
              onChange={(event) => setLanguage(event.target.value)}>
        {VOICE_LANGUAGES.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select>
      {v.active && <span className="voice-live" role="status"
                          aria-label={v.transcribing ? "Transcribing voice" : `Listening, ${time}`}>
        <span className="voice-listening-label">{v.transcribing ? "Transcribing" : "Listening"}</span>
        {!v.transcribing && <span className="voice-wave" aria-hidden="true">{Array.from({ length: 18 }, (_, i) =>
          <i key={i} style={{ "--wave-height": `${5 + ((i * 7 + 3) % 11)}px`, "--wave-delay": `${(i % 7) * -0.12}s` }} />
        )}</span>}
        {!v.transcribing && <span className="voice-time" aria-hidden="true">{time}</span>}
      </span>}
      <button type="button" className={"mic-btn" + (v.listening ? " on" : "")}
              disabled={disabled || v.transcribing} aria-pressed={v.listening}
              aria-label={v.listening ? "Finish voice input" : "Speak your message"}
              title={v.listening ? "Finish recording" : "Speak your message"} onClick={v.toggle}>
        <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
        </svg>
      </button>
      {v.error && <span className="mic-error" role="alert">{v.error}</span>}
    </span>
  );
}
