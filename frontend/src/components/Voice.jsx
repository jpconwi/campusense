/*
 * Voice.jsx - speak instead of type.
 *
 * The browser turns speech into text (Web Speech API: Chrome, Edge, Safari, Android Chrome).
 * The words go into the normal text box when the student finishes speaking, so they can
 * read, correct and send them. Nothing is recorded or stored by NEMSAI. In browsers without speech
 * recognition (for example Firefox) the button is hidden and typing works as before.
 * Note: Chrome sends the audio to Google's speech service to do the recognition.
 */
import { useEffect, useRef, useState } from "react";

const Recognition = typeof window !== "undefined"
  ? window.SpeechRecognition || window.webkitSpeechRecognition : null;

export const voiceSupported = () => Boolean(Recognition);

const LANG = "en-PH";

const ERRORS = {
  "not-allowed": "Microphone access is blocked. Allow the microphone in your browser settings, or type instead.",
  "service-not-allowed": "Microphone access is blocked. Allow the microphone in your browser settings, or type instead.",
  "audio-capture": "No microphone was found.",
  "network": "Voice input needs an internet connection.",
  "language-not-supported": "That language is not supported for voice input here.",
};

/** value / onChange work like a normal controlled text box. */
export function useVoice(value, onChange, onListeningChange) {
  const [listening, setListening] = useState(false);
  const [error, setError] = useState("");
  const [elapsed, setElapsed] = useState(0);
  const rec = useRef(null);
  const base = useRef("");
  const latest = useRef({ value, onChange, onListeningChange });
  latest.current = { value, onChange, onListeningChange };

  function stop() {
    const active = rec.current;
    if (!active) return;
    try { active.stop(); }
    catch {
      // Some browsers throw if recognition has already ended but its end event is queued.
      if (rec.current === active) rec.current = null;
      setListening(false);
    }
  }

  function start() {
    if (!Recognition || rec.current) return;
    setError("");
    setElapsed(0);
    const r = new Recognition();
    r.lang = LANG;
    // Finish the transcript when the spoken phrase ends. Recognition never submits it.
    r.continuous = false;
    r.interimResults = true;
    base.current = latest.current.value ? latest.current.value.replace(/\s+$/, "") + " " : "";
    r.onresult = (event) => {
      let said = "";
      for (let i = 0; i < event.results.length; i++) said += event.results[i][0].transcript;
      latest.current.onChange((base.current + said.trim()).slice(0, 2000));
    };
    r.onerror = (event) => {
      if (event.error !== "no-speech" && event.error !== "aborted") setError(ERRORS[event.error] || "Voice input stopped. Please try again or type.");
    };
    r.onend = () => {
      if (rec.current === r) rec.current = null;
      setListening(false);
    };
    try { r.start(); rec.current = r; setListening(true); }
    catch {
      rec.current = null;
      setListening(false);
      setError("Could not start the microphone. Check microphone permission and try again.");
    }
  }

  useEffect(() => () => { if (rec.current) rec.current.abort(); }, []);
  useEffect(() => {
    if (!listening) return undefined;
    const timer = window.setInterval(() => setElapsed((seconds) => seconds + 1), 1000);
    return () => window.clearInterval(timer);
  }, [listening]);
  useEffect(() => { latest.current.onListeningChange?.(listening); }, [listening]);
  return { supported: voiceSupported(), listening, error, elapsed,
    toggle: () => (listening ? stop() : start()) };
}

/** Mic button (+ language picker + status). Renders nothing when the browser cannot do it. */
export default function MicButton({ value, onChange, onListeningChange, disabled, compact }) {
  const v = useVoice(value, onChange, onListeningChange);
  if (!v.supported) return null;
  const time = `00:${String(v.elapsed).padStart(2, "0")}`;
  return (
    <span className={"mic-wrap" + (compact ? " compact" : "") + (v.listening ? " is-listening" : "")}>
      {v.listening && <span className="voice-live" role="status" aria-label={`Listening, ${time}`}>
        <span className="voice-listening-label">Listening</span>
        <span className="voice-wave" aria-hidden="true">{Array.from({ length: 18 }, (_, i) =>
          <i key={i} style={{ "--wave-height": `${5 + ((i * 7 + 3) % 11)}px`, "--wave-delay": `${(i % 7) * -0.12}s` }} />
        )}</span>
        <span className="voice-time" aria-hidden="true">{time}</span>
      </span>}
      <button type="button" className={"mic-btn" + (v.listening ? " on" : "")} disabled={disabled}
              aria-pressed={v.listening} aria-label={v.listening ? "Stop voice input" : "Speak your message"}
              title={v.listening ? "Stop" : "Speak instead of typing"} onClick={v.toggle}>
        <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
        </svg>
      </button>
      {v.listening && <span className="mic-status" role="status">Listening… pause when you're done. Your words will appear here; press Send when ready.</span>}
      {v.error && <span className="mic-error" role="alert">{v.error}</span>}
    </span>
  );
}
