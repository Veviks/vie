import { useEffect, useState } from "react";

import { ApiError } from "../api";
import { useMe } from "../auth";
import { isIOS, pushState, sendTest, turnOff, turnOn, type PushState } from "../push";

/** Turning push on, with the iPhone Home Screen step explained, plus a test button. */
export function NotificationsCard({ compact = false }: { compact?: boolean }) {
  const { is_demo: demo } = useMe();
  const [state, setState] = useState<PushState | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    void pushState().then(setState);
  }, []);

  const run = async (action: () => Promise<PushState | void>, done?: string) => {
    setBusy(true);
    setMessage(null);
    try {
      const next = await action();
      if (next) setState(next);
      if (done) setMessage(done);
    } catch (err) {
      setMessage(err instanceof ApiError || err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  };

  if (demo || state === null || (compact && state === "on")) return null;

  return (
    <section className="card card--roomy">
      <div className="card__header">
        <h2 className="section-title">Notifications</h2>
        {state === "on" && <span className="eyebrow">On for this phone</span>}
      </div>

      {state === "needs-home-screen" && (
        <>
          <p className="body-text">On iPhone, Vie can only send notifications once it's on your Home Screen.</p>
          <ol className="steps">
            <li>Open Vie in Safari.</li>
            <li>
              Tap <strong>Share</strong>, then <strong>Add to Home Screen</strong>.
            </li>
            <li>Open Vie from the new icon and come back here.</li>
          </ol>
        </>
      )}
      {state === "unsupported" && <p className="body-text">This browser can't receive notifications. Try Safari on iPhone, or Chrome.</p>}
      {state === "denied" && (
        <p className="body-text">
          {isIOS() ? (
            <>
              Notifications are blocked. Open <strong>Settings → Notifications → Vie</strong> and turn on Allow Notifications.
            </>
          ) : (
            <>Notifications are blocked for Vie. Allow them in this browser's site settings, then come back.</>
          )}
        </p>
      )}
      {state === "off" && (
        <>
          <p className="body-text">Reminders at your times, and money alerts when they matter. You can turn them off anytime.</p>
          <button className="button button--primary" disabled={busy} onClick={() => void run(turnOn, "Done. Try a test.")}>
            Turn on notifications
          </button>
        </>
      )}
      {state === "on" && (
        <div className="button-row">
          <button
            className="button button--secondary"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                const { devices } = await sendTest();
                setMessage(devices ? "Sent. It should arrive in a few seconds." : "No device got it. Try turning notifications off and on.");
              })
            }
          >
            Send a test
          </button>
          <button className="text-button" disabled={busy} onClick={() => void run(turnOff, "Notifications are off for this phone.")}>
            Turn off
          </button>
        </div>
      )}
      {message && (
        <p className="body-text" role="status">
          {message}
        </p>
      )}
    </section>
  );
}
