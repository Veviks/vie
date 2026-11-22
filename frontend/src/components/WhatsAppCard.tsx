import { useEffect, useState } from "react";

import { ApiError } from "../api";
import { whatsappApi, type WhatsAppCode, type WhatsAppStatus } from "../whatsapp";

/** Ask Vie questions on WhatsApp: link this account's number with a one-time code. */
export function WhatsAppCard() {
  const [status, setStatus] = useState<WhatsAppStatus | null>(null);
  const [code, setCode] = useState<WhatsAppCode | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    void whatsappApi.status().then(setStatus, () => setStatus(null));
  }, []);

  // While a code is showing, check every few seconds whether it was sent, and count down.
  useEffect(() => {
    if (!code) return;
    const timer = window.setInterval(() => {
      setNow(Date.now());
      void whatsappApi.status().then((next) => {
        setStatus(next);
        if (next.connected) setCode(null);
      });
    }, 4000);
    return () => window.clearInterval(timer);
  }, [code]);

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setMessage(null);
    try {
      await action();
    } catch (err) {
      setMessage(err instanceof ApiError ? err.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  };

  if (!status || !status.available) return null;

  const secondsLeft = code ? Math.max(0, Math.round((Date.parse(code.expires_at) - now) / 1000)) : 0;
  const expired = code !== null && secondsLeft === 0;

  return (
    <section className="card card--roomy">
      <div className="card__header">
        <h2 className="section-title">WhatsApp</h2>
        {status.connected && <span className="eyebrow">Connected</span>}
      </div>

      {status.connected ? (
        <>
          <p className="body-text">
            Ask Vie anything about your money, workouts, food, plans or lists from <span className="emphasis">{status.number}</span>
            {status.vie_number && <> by messaging {status.vie_number}</>}.
          </p>
          <button
            className="text-button text-button--danger"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                await whatsappApi.disconnect();
                setStatus({ ...status, connected: false, number: null });
              })
            }
          >
            Disconnect
          </button>
        </>
      ) : code && !expired ? (
        <>
          <p className="body-text">Send this code to Vie on WhatsApp{code.vie_number && <> at {code.vie_number}</>}:</p>
          <p className="whatsapp-code" aria-label={`Code ${code.code.split("").join(" ")}`}>
            {code.code}
          </p>
          <p className="fine-print">
            Works for {Math.floor(secondsLeft / 60)}:{String(secondsLeft % 60).padStart(2, "0")} more. This page updates once it arrives.
          </p>
          {code.link && (
            <a className="button button--primary" href={code.link} target="_blank" rel="noreferrer">
              Open WhatsApp
            </a>
          )}
        </>
      ) : (
        <>
          <p className="body-text">Message Vie a question, like "how much did I spend on eating out this week?", and get the answer from your own data.</p>
          {expired && <p className="fine-print">That code ran out. Get a new one.</p>}
          <button className="button button--secondary" disabled={busy} onClick={() =>
              void run(async () => {
                setCode(await whatsappApi.code());
                setNow(Date.now());
              })
            }>
            Connect WhatsApp
          </button>
        </>
      )}
      {message && (
        <p className="body-text" role="status">
          {message}
        </p>
      )}
    </section>
  );
}
