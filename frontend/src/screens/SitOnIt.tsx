import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router";

import { ApiError } from "../api";
import { useMe } from "../auth";
import { PageLoader } from "../components/Breath";
import { Friend } from "../components/Friend";
import { shekels, time } from "../format";
import { animate, RESTING } from "../friends";
import { pausesApi } from "../life";
import { useLook } from "../look";
import { useAsync } from "../useAsync";

const BREATH = 9; // seconds, in and out
const SAID = { drop: "Good. That money is still yours.", wish: "It's on your wish list. No rush.", buy: "Got it. Enjoy it." };

/** Sitting on something you want to buy: a breath first, then the numbers, then you decide. */
export function SitOnIt() {
  const { id } = useParams();
  const me = useMe();
  const navigate = useNavigate();
  useLook("money");
  const pause = useAsync(() => pausesApi.one(Number(id)), [id]);
  const [said, setSaid] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const p = pause.data;

  const leave = (words: string) => {
    setSaid(words);
    window.setTimeout(() => void navigate("/money", { replace: true }), 1600);
  };
  const decide = async (choice: "drop" | "wish" | "buy") => {
    if (!p) return;
    setBusy(true);
    try {
      await pausesApi.decide(p.id, choice);
      leave(SAID[choice]);
    } catch (err) {
      setBusy(false);
      setSaid(err instanceof ApiError ? err.message : "Couldn't save that. Try again.");
    }
  };

  if (pause.error)
    return (
      <main className="screen screen--full sit">
        <h1 className="title">This one's decided</h1>
        <p className="body-text">You already chose, or it isn't there anymore.</p>
        <button type="button" className="button button--primary" onClick={() => void navigate("/money", { replace: true })}>
          Back to Money
        </button>
      </main>
    );
  if (!p) return <PageLoader />;

  const morning = new Date(p.ask_at) <= new Date();
  const askAt = time(p.ask_at, me.timezone).replace(":00", "");
  const toSave = Math.max(0, p.price - p.put_aside);
  return (
    <main className="screen screen--full sit">
      <header>
        <h1 className="title">
          {p.name}, {shekels(p.price)}
        </h1>
        <p>{morning ? "You slept on it. Do you still want it?" : `It's ${time(new Date().toISOString(), me.timezone)}. Let's sit on it together.`}</p>
      </header>
      <Breathing />
      <div className="card sit__facts">
        <div>
          <span>{p.put_aside > 0 ? "Still to save" : "What it costs"}</span>
          <strong>
            {shekels(toSave)}
            {p.days_of_line ? `, ${p.days_of_line} ${p.days_of_line === 1 ? "day" : "days"} of your line` : ""}
          </strong>
        </div>
        {p.put_aside > 0 && (
          <div>
            <span>Already put aside</span>
            <strong>{shekels(p.put_aside)}</strong>
          </div>
        )}
      </div>
      <div className="sit__actions">
        <p aria-live="polite">{said}</p>
        {morning ? (
          <>
            <button type="button" className="button button--primary" disabled={busy} onClick={() => void decide("drop")}>
              Let it go
            </button>
            <button type="button" className="button button--card" disabled={busy} onClick={() => void decide("wish")}>
              Yes, put it on my wish list
            </button>
            <button type="button" className="text-button" disabled={busy} onClick={() => void decide("buy")}>
              I'm buying it
            </button>
          </>
        ) : (
          <>
            <button type="button" className="button button--primary" disabled={busy || Boolean(said)} onClick={() => leave(`Okay. I'll ask you at ${askAt}.`)}>
              Ask me tomorrow
            </button>
            <div className="sit__more">
              <button type="button" className="text-button" disabled={busy} onClick={() => void decide("drop")}>
                Let it go
              </button>
              <button type="button" className="text-button" disabled={busy} onClick={() => void decide("buy")}>
                It was planned, log it
              </button>
            </div>
          </>
        )}
      </div>
    </main>
  );
}

function Breathing() {
  const el = useRef<HTMLDivElement>(null);
  const [out, setOut] = useState(false);
  useEffect(() => {
    if (!el.current) return;
    const circles = el.current.querySelectorAll<HTMLElement>(".sit__air");
    const start = performance.now() / 1000;
    return animate(el.current, (t) => {
      const phase = ((Math.max(0, t - start)) % BREATH) / BREATH;
      circles.forEach((c) => (c.style.transform = `scale(${(0.9 - 0.14 * Math.cos(2 * Math.PI * phase)).toFixed(3)})`));
      setOut(phase >= 0.5);
    });
  }, []);
  return (
    <>
      <div className="sit__breath" ref={el} aria-hidden="true">
        <span className="sit__air sit__air--wide" />
        <span className="sit__air" />
        <Friend area="money" level={3} face={RESTING} size={165} />
      </div>
      <p className="sit__word">{out ? "And out" : "Breathe in"}</p>
    </>
  );
}
