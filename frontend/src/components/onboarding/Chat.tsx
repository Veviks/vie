import { useEffect, useRef, useState, type FormEvent } from "react";

import { ApiError } from "../../api";
import { onboardingApi, type Message, type Onboarding, type Question } from "../../onboarding";

type Props = { state: Onboarding; run: (action: () => Promise<Onboarding>) => Promise<boolean> };

const HARSH_LABELS: Record<string, string> = { soft: "Soft", direct: "Direct", brutal: "Brutal" };

/** The questionnaire: Vie asks, you answer with chips or your own words. */
export function Chat({ state, run }: Props) {
  const question = state.question;
  const [text, setText] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [sending, setSending] = useState<Message | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setPicked([]);
    setText("");
  }, [question?.key]);

  const loaded = useRef(false);
  useEffect(() => {
    // Jump straight to the latest message on load; glide for new ones.
    // The page's real bottom, so the answer bar never covers the last options.
    window.scrollTo({ top: document.documentElement.scrollHeight, behavior: loaded.current ? "smooth" : "auto" });
    loaded.current = true;
  }, [state.transcript.length, sending, question?.key]);

  if (!question) return null;

  const send = async (value: string | string[], shown: string) => {
    if (sending) return;
    setError(null);
    setSending({ role: "me", text: shown });
    try {
      await run(() => onboardingApi.answer(question.key, value));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't send that. Try again.");
    } finally {
      setSending(null);
    }
  };

  const skip = async () => {
    if (sending) return;
    setError(null);
    setSending({ role: "me", text: "Skipped", skipped: true });
    try {
      await run(() => onboardingApi.skip(question.key));
    } catch {
      setError("Couldn't skip that. Try again.");
    } finally {
      setSending(null);
    }
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const own = text.trim();
    if (question.kind === "chips") {
      const all = own ? [...picked, own] : picked;
      if (all.length) void send(all, all.join(", "));
    } else if (own) {
      void send(own, own);
    }
  };

  const multi = question.kind === "chips";
  const canSend = multi ? picked.length > 0 || text.trim().length > 0 : text.trim().length > 0;
  const waitingForVie = sending && !sending.skipped && (question.kind === "text" || (multi && text.trim()));

  return (
    <>
      <div className="chat" aria-live="polite">
        {state.transcript.map((m, i) => (
          <Bubble key={i} message={m} />
        ))}
        {sending && <Bubble message={sending} />}
        {waitingForVie && (
          <div className="bubble bubble--typing" aria-label="Vie is writing">
            <span />
            <span />
            <span />
          </div>
        )}
        {!sending && <Options question={question} picked={picked} setPicked={setPicked} onPick={(v) => void send(v, labelFor(question, v))} />}
      </div>

      <form className="composer" onSubmit={submit}>
        {error && (
          <p className="notice" role="alert">
            {error}
          </p>
        )}
        {question.kind !== "harshness" && (
          <div className="composer__row">
            <label htmlFor="answer" className="visually-hidden">
              Your answer
            </label>
            <input
              id="answer"
              className="composer__input"
              type="text"
              autoComplete="off"
              enterKeyHint="send"
              inputMode={question.kind === "money" ? "decimal" : "text"}
              maxLength={500}
              placeholder={question.placeholder || (multi ? "Or write your own" : question.kind === "time" ? "Or type a time, like 7:15" : "Type your answer")}
              value={text}
              onChange={(e) => setText(e.target.value)}
            />
            <button type="submit" className="composer__send" aria-label="Send" disabled={!!sending || !canSend}>
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M12 19V5M5 12l7-7 7 7" />
              </svg>
            </button>
          </div>
        )}
        <button type="button" className="text-button ob-skip" disabled={!!sending} onClick={() => void skip()}>
          Skip this question
        </button>
      </form>
    </>
  );
}

function labelFor(question: Question, value: string): string {
  return question.kind === "harshness" ? HARSH_LABELS[value] ?? value : value;
}

function Bubble({ message }: { message: Message }) {
  const cls = message.role === "me" ? "bubble bubble--me" + (message.skipped ? " bubble--skipped" : "") : "bubble";
  return <div className={cls}>{message.text}</div>;
}

type OptionsProps = {
  question: Question;
  picked: string[];
  setPicked: (p: string[]) => void;
  onPick: (value: string) => void;
};

function Options({ question, picked, setPicked, onPick }: OptionsProps) {
  if (question.kind === "harshness") {
    return (
      <div className="harsh-list" role="radiogroup" aria-label="How harsh">
        {question.options.map((o) => (
          <button key={o} type="button" role="radio" aria-checked={false} className="harsh-option" onClick={() => onPick(o)}>
            <span className="harsh-option__name">{HARSH_LABELS[o]}</span>
            <span className="harsh-option__sample">"{question.samples[o]}"</span>
          </button>
        ))}
      </div>
    );
  }
  if (!question.options.length) return null;
  if (question.kind === "chips") {
    const toggle = (o: string) => setPicked(picked.includes(o) ? picked.filter((p) => p !== o) : [...picked, o]);
    return (
      <div className="ob-options">
        {question.options.map((o) => {
          const on = picked.includes(o);
          return (
            <button key={o} type="button" aria-pressed={on} className={"ob-chip" + (on ? " ob-chip--on" : "")} onClick={() => toggle(o)}>
              {on && (
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d="M20 6 9 17l-5-5" />
                </svg>
              )}
              {o}
            </button>
          );
        })}
      </div>
    );
  }
  // One tap answers: choices, times, and suggestions for free-text questions.
  return (
    <div className="ob-options">
      {question.options.map((o) => (
        <button key={o} type="button" className="ob-chip" onClick={() => onPick(o)}>
          {o}
        </button>
      ))}
    </div>
  );
}
