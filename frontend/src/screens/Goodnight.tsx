import { useEffect, useRef, useState, type CSSProperties, type FormEvent } from "react";
import { useNavigate } from "react-router";

import { ApiError } from "../api";
import { Friend } from "../components/Friend";
import { Grow } from "../components/Grow";
import { TickFace } from "../components/TickFace";
import { animate } from "../friends";
import { checkInApi } from "../life";
import { useLook } from "../look";
import { useAsync } from "../useAsync";

const MOODS = ["Heavy", "Meh", "Okay", "Good", "Lovely"];

/** The end of the day: how it went in Vie's words, how it felt, one line of your own, and tomorrow's one thing. */
export function Goodnight() {
  useLook("night");
  const navigate = useNavigate();
  const tonight = useAsync(() => checkInApi.tonight(), []);
  const recap = useAsync(() => checkInApi.recap(), []);
  const [mood, setMood] = useState(3);
  const [line, setLine] = useState("");
  const [tomorrow, setTomorrow] = useState("");
  const [state, setState] = useState<"open" | "saving" | "asleep">("open");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const saved = tonight.data?.saved;
    if (!saved) return;
    setMood(saved.mood);
    setLine(saved.line ?? "");
    setTomorrow(saved.tomorrow ?? "");
  }, [tonight.data]);

  const save = async (e: FormEvent) => {
    e.preventDefault();
    setState("saving");
    setError(null);
    try {
      await checkInApi.save(mood, line.trim(), tomorrow.trim());
      setState("asleep");
      window.setTimeout(() => void navigate("/", { replace: true }), 2200);
    } catch (err) {
      setState("open");
      setError(err instanceof ApiError ? err.message : "Couldn't save that. Try again.");
    }
  };

  return (
    <main className="screen screen--full">
      <form className="goodnight" onSubmit={(e) => void save(e)}>
        <button type="button" className="icon-button goodnight__close" aria-label="Not tonight" onClick={() => void navigate("/", { replace: true })}>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" aria-hidden="true">
            <path d="M18 6 6 18M6 6l12 12" />
          </svg>
        </button>
        <h1 className="title">{recap.data ? `Your ${dayName(recap.data.date)}` : "Your day"}</h1>
        {(recap.data || !recap.error) && (
          <Grow>
            {recap.data ? (
              <section className="card recap" aria-label="How your day went">
                <p className="recap__says">{recap.data.text}</p>
                {recap.data.rows.map((r) => (
                  <div key={r.area} className="recap__row">
                    <span className="recap__who">{r.area === "todo" ? <TickFace done={r.level >= 4} tint="mind" /> : <Friend area={r.area} level={r.level} size={40} />}</span>
                    <span>
                      {r.title}
                      {r.note && <span className="eyebrow">{r.note}</span>}
                    </span>
                  </div>
                ))}
              </section>
            ) : (
              <p className="recap__wait" role="status">
                Looking back at your day…
              </p>
            )}
          </Grow>
        )}
        <h2 className="goodnight__ask">How did it feel?</h2>
        <Cloud mood={mood} asleep={state === "asleep"} />
        <div className="moods" role="radiogroup" aria-label="How today felt">
          {MOODS.map((m, i) => (
            <button key={m} type="button" role="radio" aria-checked={mood === i} className={"moods__one" + (mood === i ? " moods__one--on" : "")} style={{ "--tone": `var(--mood-${i})` } as CSSProperties} onClick={() => setMood(i)}>
              {m}
            </button>
          ))}
        </div>
        <label className="goodnight__field">
          One line about today
          <input type="text" maxLength={300} autoComplete="off" value={line} onChange={(e) => setLine(e.target.value)} />
        </label>
        <label className="goodnight__field">
          Tomorrow's one thing
          <input type="text" maxLength={200} autoComplete="off" value={tomorrow} onChange={(e) => setTomorrow(e.target.value)} />
        </label>
        <div className="goodnight__end">
          <p aria-live="polite">{state === "asleep" ? "Saved. See you in the morning." : (tonight.data?.notes[mood] ?? "")}</p>
          {error && (
            <p className="notice" role="alert">
              {error}
            </p>
          )}
          <button className="button button--primary" type="submit" disabled={state !== "open"}>
            {state === "saving" ? "Saving…" : "Good night"}
          </button>
        </div>
      </form>
    </main>
  );
}

const dayName = (iso: string) => new Intl.DateTimeFormat("en-US", { weekday: "long", timeZone: "UTC" }).format(new Date(`${iso}T00:00:00Z`));

function Cloud({ mood, asleep }: { mood: number; asleep: boolean }) {
  const el = useRef<SVGSVGElement>(null);
  useEffect(() => {
    if (!el.current) return;
    const blob = el.current.querySelector("g");
    return animate(el.current, (t) => {
      const b = Math.sin(t * 1.3);
      blob?.setAttribute("transform", `translate(0 ${(4 * b).toFixed(1)}) scale(${(1 + 0.02 * b).toFixed(3)} ${(1 - 0.02 * b).toFixed(3)})`);
    });
  }, []);
  const eye = asleep ? 1.4 : 7 + mood * 0.5;
  return (
    <svg ref={el} className="goodnight__cloud" viewBox="-84 -80 168 160" role="img" aria-label={`Feeling: ${MOODS[mood]}`}>
      <defs>
        <radialGradient id="mood" cx=".34" cy=".26" r=".85">
          <stop offset="0" style={{ stopColor: "var(--white)" }} />
          <stop offset=".55" style={{ stopColor: `var(--mood-${mood})` }} />
          <stop offset="1" style={{ stopColor: `var(--mood-${mood}-edge)` }} />
        </radialGradient>
      </defs>
      <g>
        <path d="M-40 44C-74 44 -76 2 -46 -4C-48 -42 -6 -58 14 -36C38 -52 66 -28 54 -4C78 8 68 46 38 44Z" fill="url(#mood)" />
        <g className="goodnight__ink">
          <ellipse cx="-17" cy="2" rx="6" ry={eye} />
          <ellipse cx="17" cy="2" rx="6" ry={eye} />
        </g>
        <g className="friend__cheek">
          <ellipse cx="-31" cy="14" rx="7" ry="4.5" />
          <ellipse cx="31" cy="14" rx="7" ry="4.5" />
        </g>
        <path className="goodnight__mouth" d={`M-10 ${22 - mood}Q0 ${12 + mood * 5} 10 ${22 - mood}`} />
      </g>
    </svg>
  );
}
