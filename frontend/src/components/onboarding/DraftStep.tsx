import { useEffect, useRef, useState } from "react";

import { ApiError } from "../../api";
import { onboardingApi, type Onboarding } from "../../onboarding";
import { Breath } from "../Breath";

type Props = { state: Onboarding; run: (action: () => Promise<Onboarding>) => Promise<boolean> };

/** Step 6: Vie's first draft of the manifesto. Keep it, rewrite it, or write your own. */
export function DraftStep({ state, run }: Props) {
  const draft = state.draft;
  const [text, setText] = useState(draft?.text ?? "");
  const [own, setOwn] = useState(false);
  const [busy, setBusy] = useState<"draft" | "save" | null>(draft ? null : "draft");
  const [error, setError] = useState<string | null>(null);
  const area = useRef<HTMLTextAreaElement>(null);
  const started = useRef(false);

  useEffect(() => {
    if (draft || started.current) return;
    started.current = true; // StrictMode runs effects twice; write one draft
    run(() => onboardingApi.draft())
      .catch(() => setError("Couldn't write a draft. Write your own, or try again."))
      .finally(() => setBusy(null));
  }, [draft, run]);

  useEffect(() => {
    if (draft && !own) setText(draft.text);
  }, [draft, own]);

  const rewrite = async () => {
    setBusy("draft");
    setError(null);
    setOwn(false);
    try {
      await run(() => onboardingApi.draft());
    } catch {
      setError("Couldn't rewrite it. Try again.");
    } finally {
      setBusy(null);
    }
  };

  const keep = async () => {
    setBusy("save");
    setError(null);
    try {
      await run(() => onboardingApi.manifesto(text));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save it. Try again.");
      setBusy(null);
    }
  };

  const writeOwn = () => {
    setOwn(true);
    setText("");
    area.current?.focus();
  };

  if (busy === "draft") {
    return (
      <div className="ob-waiting">
        <Breath size={56} />
        <p className="body-text">{draft ? "Writing a different version…" : "Writing your first draft from everything you told me…"}</p>
      </div>
    );
  }

  const pillars = own ? [] : (draft?.pillars ?? []);
  const words = text.split(/\s+/).filter(Boolean).length;

  return (
    <>
      <div className="bubble">{own ? "Go ahead. Write it the way you'd say it to yourself." : "Here's a first draft from everything you told me. It's yours, so change anything."}</div>

      <section className="card card--roomy">
        <div className="card__header">
          <label htmlFor="draft" className="section-title">
            Your manifesto
          </label>
          <span className="eyebrow">{own ? `${words} ${words === 1 ? "word" : "words"}` : `Draft ${draft?.number ?? 1}`}</span>
        </div>
        <textarea
          ref={area}
          id="draft"
          className="manifesto-input manifesto-input--draft"
          value={text}
          placeholder="How do you want to live? Money, your body, your mind, the people you love."
          onChange={(e) => setText(e.target.value)}
        />
      </section>

      {pillars.length > 0 && (
        <section className="found">
          <div className="card__header found__header">
            <h2 className="section-title">Pillars I found</h2>
            <span className="eyebrow">{pillars.length} areas</span>
          </div>
          <div className="found__grid">
            {pillars.map((p) => (
              <div key={p.name} className={"found-pillar" + (p.name === "Love" ? " found-pillar--accent" : p.name === "Body" ? " found-pillar--soft" : "")}>
                <span className="found-pillar__name">{p.name}</span>
                <span className="found-pillar__line">{p.line}</span>
              </div>
            ))}
          </div>
        </section>
      )}

      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}

      <div className="ob-actions">
        <button type="button" className="button button--primary" disabled={busy !== null || words < 3} onClick={() => void keep()}>
          {busy === "save" ? "Saving…" : own ? "Use my words" : "Looks like me"}
        </button>
        <div className="button-row">
          <button type="button" className="button button--outline button--grow" disabled={busy !== null} onClick={() => void rewrite()}>
            {own ? "Show me a draft" : "Rewrite it"}
          </button>
          {!own && (
            <button type="button" className="button button--chip button--grow" disabled={busy !== null} onClick={writeOwn}>
              I'll write my own
            </button>
          )}
        </div>
      </div>
    </>
  );
}
