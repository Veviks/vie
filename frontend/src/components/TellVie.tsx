import { useEffect, useRef, useState, type FormEvent } from "react";

import { ApiError } from "../api";
import { still } from "../friends";
import { tellApi, type Told } from "../life";
import { moneyApi } from "../money";
import { Grow } from "./Grow";

const HINTS = ["coffee 18, ran 5k, call mom at 7", "Can I afford the running shoes?"];
const NUMBERS = ["", "", "both", "all three", "all four", "all five"];

/** One line for everything: what you spent, did, ate or want to remember, or a question. */
export function TellVie({ onChange }: { onChange: () => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [told, setTold] = useState<Told | null>(null);
  const [reaction, setReaction] = useState<string | null>(null);
  const [hints, setHints] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const input = useRef<HTMLInputElement>(null);
  const card = useRef<HTMLDivElement>(null);

  // Once the card has opened, make sure all of it can be seen.
  useEffect(() => {
    if (!told) return;
    const timer = window.setTimeout(() => card.current?.scrollIntoView({ block: "nearest", behavior: still() ? "auto" : "smooth" }), 540);
    return () => window.clearTimeout(timer);
  }, [told]);

  const send = async (e: FormEvent) => {
    e.preventDefault();
    if (!text.trim() || busy) return;
    setBusy(true);
    setError(null);
    setTold(null);
    setReaction(null);
    setHints(false);
    try {
      const result = await tellApi.tell(text.trim());
      setText("");
      setTold(result);
      input.current?.blur(); // the keyboard makes room for the answer
      if (result.logged.length) onChange();
      const bought = result.logged.filter((l) => l.kind === "expense").at(-1);
      // What Vie thinks about it takes a few seconds; the list shows first.
      if (bought)
        moneyApi.reaction(bought.id).then(
          (r) => setReaction(r.text),
          () => undefined,
        );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save that. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const undo = async () => {
    if (!told) return;
    setBusy(true);
    const results = await Promise.allSettled(told.logged.map(tellApi.undo));
    setBusy(false);
    const kept = told.logged.filter((_, i) => results[i].status === "rejected");
    setTold(kept.length ? { ...told, logged: kept } : null);
    setReaction(null);
    if (kept.length) setError("Couldn't take everything back. Try again.");
    onChange();
  };

  const count = told?.logged.length ?? 0;
  const title = count > 1 ? `Got it, ${NUMBERS[count] ?? "all of it"}` : count === 1 ? "Got it" : told?.answer ? "Here's what I see" : "I didn't catch that";

  return (
    <div className="tell">
      <form className={"tell__bar" + (busy ? " tell__bar--busy" : "")} onSubmit={(e) => void send(e)}>
        <input
          ref={input}
          type="text"
          aria-label="Tell Vie anything"
          placeholder={busy ? "One second…" : "Tell Vie anything"}
          maxLength={300}
          autoComplete="off"
          enterKeyHint="send"
          value={text}
          onChange={(e) => setText(e.target.value)}
          onFocus={() => setHints(true)}
          onBlur={() => setHints(false)}
        />
        <button type="submit" aria-label="Send to Vie" disabled={busy}>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M12 19V5M6 11l6-6 6 6" />
          </svg>
        </button>
      </form>
      <Grow className="tell__under">
        {hints && !text && !told && (
          <div className="tell__hints chip-scroller">
            {HINTS.map((h) => (
              <button key={h} type="button" className="filter-chip" onPointerDown={(e) => e.preventDefault()} onClick={() => setText(h)}>
                {h}
              </button>
            ))}
          </div>
        )}
        {error && (
          <p className="notice" role="alert">
            {error}
          </p>
        )}
        {told && (
          <div ref={card} className="tell__card" role="status">
            <h2 className="section-title">{title}</h2>
            {told.logged.map((l) => (
              <div key={`${l.kind}${l.id}`} className="tell__row">
                <span className="tell__dot" style={{ background: `var(--${l.area}-orb)` }} aria-hidden="true" />
                <span>
                  {l.what}
                  <span className="eyebrow">{l.where}</span>
                </span>
              </div>
            ))}
            {reaction && <p className="tell__says">{reaction}</p>}
            {told.answer && <p className="tell__answer">{told.answer}</p>}
            {told.missed.length > 0 && <p className="eyebrow">Not sure what to do with: {told.missed.join(", ")}</p>}
            <div className="tell__actions">
              {count > 0 && (
                <button type="button" className="text-button" disabled={busy} onClick={() => void undo()}>
                  Undo
                </button>
              )}
              <button type="button" className="button button--dark button--small" onClick={() => setTold(null)}>
                Good
              </button>
            </div>
          </div>
        )}
      </Grow>
    </div>
  );
}
