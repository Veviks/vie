import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";

import { ApiError } from "../api";
import { AREA_NAMES, type AreaKey } from "../friends";
import { yearApi, type GoalDraft, type Year, type YearTalk as Talk } from "../life";
import { Friend } from "./Friend";

const AREAS: AreaKey[] = ["money", "body", "mind", "love", "work", "home"];
const MAX_AREAS = 3;
const DEFAULT_ROOM = 1;

type Draft = GoalDraft & { size: number }; // size: how many quarters easier (-) or bolder (+)
type Step = Talk["step"] | "building" | "done";

const list = (names: string[]) => (names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`);

function targetOf(d: Draft): number {
  const n = Math.round((d.target * (1 + 0.25 * d.size)) / d.step) * d.step;
  return Math.max(Math.min(d.step, d.target), n);
}
const titleOf = (d: Draft) => d.title.replace("{n}", (d.measure === "money" ? "₪" : "") + targetOf(d).toLocaleString("en-US"));

// The same sums as the server's (services/year.py), so a goal reads the same before and after it's saved.
const MONTHS = 365 / 30.4;
function paceOf(d: Draft): string {
  const n = targetOf(d);
  if (d.measure === "money") return `About ₪${(Math.max(1, Math.round(n / MONTHS / 10)) * 10).toLocaleString("en-US")} a month`;
  const week = Math.round((n / 365) * 7);
  const month = Math.round((n / 365) * 7 * 4.35);
  if (n / 52 >= 0.9) return week === 1 ? "About once a week" : `About ${week} a week`;
  return month > 1 ? `About ${month} a month` : "About one a month";
}

type Props = { year: Year; onDone: (year: Year) => void; onLeave?: () => void; onTalking: () => void };

/** The talk that turns into goals: a dream, where to look closer, a few questions, and a plan to approve. */
export function YearTalk({ year, onDone, onLeave, onTalking }: Props) {
  const saved = year.talk;
  const more = year.goals.length > 0; // adding to a year that already has goals
  const [step, setStep] = useState<Step>(more ? "areas" : saved.step === "plan" ? "room" : (saved.step ?? "hello"));
  const [dream, setDream] = useState(saved.dream ?? "");
  const [areas, setAreas] = useState<AreaKey[]>(more ? [] : (saved.areas ?? []));
  const [at, setAt] = useState(more ? 0 : (saved.at ?? 0));
  const [answers, setAnswers] = useState<NonNullable<Talk["answers"]>>(more ? {} : (saved.answers ?? {}));
  const [follows, setFollows] = useState<NonNullable<Talk["follows"]>>(more ? {} : (saved.follows ?? {}));
  const [room, setRoom] = useState<number | null>(more ? null : (saved.room ?? null));
  const [react, setReact] = useState("");
  const [text, setText] = useState("");
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [finished, setFinished] = useState<Year | null>(null);
  const top = useRef<HTMLDivElement>(null);

  // Kept on the server after every step, so closing the app loses nothing.
  useEffect(() => {
    if (step === "building" || step === "done" || (step === "hello" && !saved.step)) return;
    yearApi.saveTalk({ step, dream, areas, at, answers, follows, room }).catch(() => undefined);
  }, [step, at, areas, room]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [step, at]);

  const area = areas[Math.floor(at / 2)];
  const isFollow = at % 2 === 1;
  const last = areas.length * 2;
  const about = year.areas.find((a) => a.key === area);
  const own = area && follows[area];
  const question = about && (isFollow ? (own?.follow ?? about.follow) : about.question);
  const options = !about ? [] : isFollow ? (own ? own.options.map((t) => ({ text: t, react: "" })) : about.follow_options) : about.options;
  const fail = (err: unknown) => setError(err instanceof ApiError ? err.message : "Something got stuck. Try again.");

  const go = (next: Step, extra?: () => void) => {
    setError(null);
    setText("");
    extra?.();
    setStep(next);
  };
  const forward = (by = 1) => {
    setText("");
    setAt(at + by);
    if (at + by >= last) setStep("room");
  };

  const answer = async (words: string, reply: string | null) => {
    if (!area || busy) return;
    setError(null);
    let said = reply;
    if (said === null || (isFollow && said === "")) {
      // Their own words: Vie answers them, and may ask its next question about them.
      setBusy(true);
      try {
        const heard = await yearApi.react(area, isFollow ? "follow" : "main", words);
        said = heard.react;
        if (!isFollow && heard.follow && heard.options) setFollows({ ...follows, [area]: { follow: heard.follow, options: heard.options } });
      } catch {
        said = "I'll remember you said that.";
      }
      setBusy(false);
    } else if (!isFollow) {
      const { [area]: _dropped, ...rest } = follows;
      setFollows(rest);
    }
    setAnswers({ ...answers, [area]: isFollow ? [answers[area]?.[0] ?? "", words] : [words] });
    setReact(said);
    forward();
  };

  const hear = async () => {
    if (!dream.trim()) return go("areas");
    setBusy(true);
    try {
      const { areas: heard } = await yearApi.hear(dream.trim());
      setAreas(heard.slice(0, MAX_AREAS));
      setReact(heard.length ? `I heard ${list(heard.map((a) => AREA_NAMES[a].toLowerCase()))} in that.` : "");
    } catch {
      setReact("");
    }
    setBusy(false);
    go("areas");
  };

  const build = async (choice: number) => {
    setRoom(choice);
    go("building");
    try {
      const told = areas.filter((a) => answers[a]?.[0]).map((a) => ({ area: a, main: answers[a]![0], follow: answers[a]![1] ?? "" }));
      if (!told.length) {
        go("areas");
        setReact("Tell me about at least one, so I have something to build from.");
        return;
      }
      const plan = await yearApi.build(dream.trim(), told, choice);
      setDrafts(plan.map((d) => ({ ...d, size: 0 })));
      setStep("plan");
    } catch (err) {
      setStep("room");
      fail(err);
    }
  };

  const approve = async () => {
    setBusy(true);
    setError(null);
    onTalking(); // stay here for the last screen even though there are goals now
    try {
      setFinished(await yearApi.approve(drafts.map(({ size, ...d }) => ({ ...d, target: targetOf({ ...d, size }) })), room ?? DEFAULT_ROOM));
      setStep("done");
    } catch (err) {
      fail(err);
    } finally {
      setBusy(false);
    }
  };

  const back = () => {
    setReact("");
    if (step === "dream") go("hello");
    else if (step === "areas") more && onLeave ? onLeave() : go("dream");
    else if (step === "room") go("ask", () => setAt(Math.max(0, last - 1)));
    else if (at === 0) go("areas");
    else {
      setText("");
      setAt(at - 1);
    }
  };
  const skip = () => {
    setReact("");
    if (step === "dream") go("areas", () => setDream(""));
    else if (step === "areas") {
      if (!areas.length) setAreas(["money", "body", "love"]);
      go("ask", () => setAt(0));
    } else if (step === "room") void build(DEFAULT_ROOM);
    else {
      setReact("No problem.");
      forward(isFollow ? 1 : 2);
    }
  };

  const roomSays = year.room[room ?? DEFAULT_ROOM]?.react ?? "";
  const alert = error && (
    <p className="notice" role="alert">
      {error}
    </p>
  );

  if (step === "hello")
    return (
      <div className="talk" ref={top}>
        <div className="talk__crowd">
          {AREAS.map((a, i) => (
            <Friend key={a} area={a} level={i % 2 ? 3 : 4} size={112} />
          ))}
        </div>
        <h1 className="talk__title talk__title--big">Let's find out what you want from {year.year}</h1>
        <p className="talk__lead">You don't need goals yet. I'll ask, you answer, and we'll build them together.</p>
        <button type="button" className="button button--primary talk__next" onClick={() => go("dream")}>
          Ask me
        </button>
      </div>
    );

  if (step === "building")
    return (
      <div className="talk talk--middle">
        <div className="talk__crowd">
          {AREAS.map((a) => (
            <Friend key={a} area={a} level={3} size={96} />
          ))}
        </div>
        <h1 className="talk__title" role="status">
          Putting your year together
        </h1>
        <p className="talk__lead">Reading everything you told me</p>
      </div>
    );

  if (step === "plan")
    return (
      <div className="talk">
        <h1 className="talk__title">This is what I heard</h1>
        <p className="talk__lead talk__lead--small">{drafts.length ? roomSays : "Nothing here yet. Let's talk a bit more."}</p>
        <div className="talk__plan">
          {drafts.map((d, i) => {
            const change = (by: number) => setDrafts(drafts.map((x, j) => (j === i ? { ...x, size: Math.max(-3, Math.min(4, x.size + by)) } : x)));
            return (
              <section key={`${d.area}${i}`} className="talk__goal">
                <div className="with-friend">
                  <Friend area={d.area} level={4} size={84} />
                  <div>
                    <h2>{titleOf(d)}</h2>
                    <p>{paceOf(d)}</p>
                    <p className="eyebrow">{d.how}</p>
                  </div>
                </div>
                {d.said && <p className="eyebrow talk__said">You said: {d.said}</p>}
                <div className="talk__sizes">
                  <button type="button" disabled={d.size <= -3} onClick={() => change(-1)}>
                    Easier
                  </button>
                  <button type="button" disabled={d.size >= 4} onClick={() => change(1)}>
                    Bolder
                  </button>
                  <button type="button" onClick={() => setDrafts(drafts.filter((_, j) => j !== i))}>
                    Not this
                  </button>
                </div>
              </section>
            );
          })}
        </div>
        {alert}
        <div className="talk__end">
          <button type="button" className="button button--card" onClick={() => go("areas")}>
            Ask me more
          </button>
          <button type="button" className="button button--primary button--grow" disabled={busy || !drafts.length} onClick={() => void approve()}>
            {busy ? "Saving…" : more ? "Add to my year" : "Start my year"}
          </button>
        </div>
      </div>
    );

  if (step === "done" && finished)
    return (
      <div className="talk">
        <div className="talk__crowd talk__crowd--done">
          {drafts.map((d, i) => (
            <Friend key={i} area={d.area} level={4} size={116} />
          ))}
        </div>
        <h1 className="talk__title talk__title--big talk__title--center">Your {year.year} is on</h1>
        <p className="talk__lead talk__title--center">{roomSays}</p>
        <div className="talk__plan">
          {drafts.map((d, i) => (
            <div key={i} className="talk__settled">
              <strong>{titleOf(d)}</strong>
              <span className="eyebrow">{paceOf(d)}</span>
            </div>
          ))}
        </div>
        <button type="button" className="button button--primary talk__next" onClick={() => onDone(finished)}>
          Show me my year
        </button>
      </div>
    );

  const progress = Math.round((100 * (step === "dream" ? 1 : step === "areas" ? 2 : step === "room" ? last + 3 : at + 3)) / (last + 4));
  const screens: Record<string, { says: string; asks: string; body: ReactNode }> = {
    dream: {
      says: "Close your eyes for a second.",
      asks: `It's December 31, ${year.year}. What are you happy about?`,
      body: (
        <>
          <textarea className="talk__dream" aria-label="Your answer" placeholder="Anything. Big, small, silly." maxLength={1000} value={dream} onChange={(e) => setDream(e.target.value)} />
          <p className="talk__hint">Stuck? Tap one to start.</p>
          <div className="chips">
            {year.sparks.map((s) => (
              <button key={s} type="button" className="talk__spark" onClick={() => setDream(dream.trim() ? `${dream.trim().replace(/[.]?$/, ". ")}${s}` : s)}>
                {s}
              </button>
            ))}
          </div>
          <button type="button" className="button button--primary talk__next" disabled={busy} onClick={() => void hear()}>
            {busy ? "Listening…" : "That's it"}
          </button>
        </>
      ),
    },
    areas: {
      says: react || "Pick up to three.",
      asks: "Where should we look closer?",
      body: (
        <>
          <div className="talk__areas">
            {AREAS.map((a) => (
              <button key={a} type="button" aria-pressed={areas.includes(a)} onClick={() => setAreas(areas.includes(a) ? areas.filter((x) => x !== a) : [...areas, a].slice(-MAX_AREAS))}>
                <Friend area={a} level={areas.includes(a) ? 4 : 2} size={92} />
                {AREA_NAMES[a]}
              </button>
            ))}
          </div>
          <button
            type="button"
            className="button button--primary talk__next"
            disabled={!areas.length}
            onClick={() =>
              go("ask", () => {
                setAt(0);
                setReact(`Let's start with ${AREA_NAMES[areas[0]].toLowerCase()}.`);
              })
            }
          >
            {areas.length ? `Go with ${areas.length === 1 ? "this one" : `these ${areas.length}`}` : "Pick at least one"}
          </button>
        </>
      ),
    },
    ask: {
      says: busy ? "Listening…" : react,
      asks: question ?? "",
      body: (
        <>
          <div className="talk__options">
            {options.map((o) => (
              <button key={o.text} type="button" disabled={busy} aria-pressed={area ? answers[area]?.[isFollow ? 1 : 0] === o.text : false} onClick={() => void answer(o.text, o.react)}>
                {o.text}
              </button>
            ))}
          </div>
          <form
            className="talk__own"
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              if (text.trim()) void answer(text.trim(), null);
            }}
          >
            <input type="text" aria-label="Say it your way" placeholder="Or say it your way" maxLength={300} autoComplete="off" value={text} onChange={(e) => setText(e.target.value)} />
            <button type="submit" aria-label="Send" disabled={busy || !text.trim()}>
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M12 19V5M6 11l6-6 6 6" />
              </svg>
            </button>
          </form>
        </>
      ),
    },
    room: {
      says: "Last one, and be honest.",
      asks: "How much room does your life have right now?",
      body: (
        <div className="talk__options">
          {year.room.map((r, i) => (
            <button key={r.text} type="button" aria-pressed={room === i} onClick={() => void build(i)}>
              {r.text}
            </button>
          ))}
        </div>
      ),
    },
  };
  const now = screens[step];
  return (
    <div className="talk">
      <header className="talk__header">
        <button type="button" className="icon-button" aria-label="Back" onClick={back}>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="m15 18-6-6 6-6" />
          </svg>
        </button>
        <div className="progress" role="progressbar" aria-label={`Your ${year.year}`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={progress}>
          <div className="progress__fill" style={{ width: `${progress}%` }} />
        </div>
        <button type="button" className="text-button" disabled={busy} onClick={skip}>
          Skip
        </button>
      </header>
      {step === "ask" && area && <Friend key={area} area={area} level={isFollow ? 2 : 3} size={136} className="talk__friend" />}
      <p className="talk__says" aria-live="polite">
        {now?.says}
      </p>
      <h1 className="talk__title">{now?.asks}</h1>
      {alert}
      {now?.body}
    </div>
  );
}
