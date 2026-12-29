import { useMemo, useState } from "react";
import { Link } from "react-router";

import { useMe } from "../auth";
import { bodyApi, clock, mealLabel, type BodyToday, type MealType } from "../body";
import { calendarApi } from "../calendar";
import { Bell } from "../components/Bell";
import { Bubble, CrewChips } from "../components/Bubble";
import { CategoryBar } from "../components/CategoryBar";
import { DayLine, type Moment } from "../components/DayLine";
import { DemoNote } from "../components/DemoNote";
import { Friend } from "../components/Friend";
import { FriendPanel } from "../components/FriendPanel";
import { Grow } from "../components/Grow";
import { MailCard } from "../components/MailCard";
import { ManifestoCard } from "../components/ManifestoCard";
import { ScheduleCard } from "../components/ScheduleCard";
import { TellVie } from "../components/TellVie";
import { TodoCard } from "../components/TodoCard";
import { shekels } from "../format";
import { AREA_NAMES } from "../friends";
import { keep } from "../kept";
import { checkInApi, crewApi, type Crew } from "../life";
import { hourIn, lookAt, useHour, useLook } from "../look";
import { manifestoApi, type Pillar } from "../manifesto";
import { moneyApi } from "../money";
import { useAsync } from "../useAsync";

const HELLO = { morning: "Good morning", afternoon: "Good afternoon", evening: "Good evening", night: "Good night" };
const BEDTIME = 22.5;

export function Home() {
  const me = useMe();
  const now = useHour(me.timezone);
  const [looking, setLooking] = useState<number | null>(null); // the hour being looked at on the day line
  const hour = looking ?? now;
  const look = lookAt(hour);
  useLook(look);

  const money = useAsync(() => moneyApi.today(), [], "money.today");
  const schedule = useAsync(() => calendarApi.today(), [], "calendar.today");
  const body = useAsync(() => bodyApi.today(), [], "body.today");
  const crew = useAsync(() => crewApi.all(), [], "crew");
  const pillars = useAsync(() => manifestoApi.pillars(), [], "pillars");
  const tonight = useAsync(() => checkInApi.tonight(), []);
  const [changed, setChanged] = useState<Crew[] | null>(null); // the crew after a tick, until the next load
  const [told, setTold] = useState(0);
  const friends = changed ?? crew.data;

  const ticked = (next: Crew[]) => {
    setChanged(next);
    keep("crew", next);
  };

  const refresh = () => {
    crew.reload();
    setChanged(null);
    money.reload();
    body.reload();
    schedule.reload();
    setTold((n) => n + 1);
  };

  const moments = useMemo<Moment[]>(() => {
    const at = (iso: string) => hourIn(me.timezone, new Date(iso));
    return [
      ...(schedule.data?.events ?? []).filter((e) => e.start && !e.all_day).map((e) => ({ hour: at(e.start!), text: e.title })),
      ...(money.data?.expenses ?? []).map((e) => ({ hour: at(e.occurred_at), text: `${e.name}, ${shekels(e.amount)}` })),
      ...(body.data?.meals ?? []).map((m) => ({ hour: at(m.eaten_at), text: mealLabel(m.meal_type) })),
    ].filter((m) => m.hour >= 6);
  }, [schedule.data, money.data, body.data, me.timezone]);

  const firstName = me.name.split(" ")[0] || "there";
  const date = new Intl.DateTimeFormat("en-US", { weekday: "long", month: "long", day: "numeric", timeZone: me.timezone }).format(new Date());

  return (
    <>
      <div className="home-top">
        {look === "night" && <Stars />}
        <header className="home-hello">
          <Link to="/account" className="avatar avatar--card" aria-label="Your account">
            {firstName[0]?.toUpperCase()}
          </Link>
          <div className="home-hello__text">
            <span>{date}</span>
            <h1>
              {HELLO[look as keyof typeof HELLO]}, {firstName}
            </h1>
          </div>
          <Bell />
        </header>
        {friends ? (
          <HomeFriends crew={friends} pillars={pillars.data} asleep={hour >= BEDTIME || hour < 5} onCrew={ticked} />
        ) : (
          <div className="living" aria-busy={!crew.error}>
            {crew.error && <p className="body-text living__error">{crew.error}</p>}
          </div>
        )}
        <DayLine hour={now} moments={moments} onMove={setLooking} />
        <TellVie onChange={refresh} />
      </div>

      {tonight.data?.evening && !tonight.data.saved && (
        <Link to="/goodnight" className="card night-card">
          <span>
            <span className="section-title">How did today go?</span>
            <span className="eyebrow">Vie sums it up, you add how it felt</span>
          </span>
          <span className="night-card__moon" aria-hidden="true" />
        </Link>
      )}

      {me.is_demo && <DemoNote />}

      {me.needs_onboarding && (
        <Link to="/onboarding" className="card card--accent finish-setup">
          <span className="eyebrow">About 10 minutes</span>
          <span className="finish-setup__title">Finish setting up Vie</span>
          <span className="body-text body-text--on-accent">A few questions, and Vie drafts your manifesto, budgets, routine and reminders. You approve every part.</span>
        </Link>
      )}

      <TodoCard version={told} />

      <ManifestoCard />

      {schedule.data && <ScheduleCard data={schedule.data} timeZone={me.timezone} />}

      <Link to="/money" className="card card-link" aria-label="Money today">
        <h2 className="section-title">Money today</h2>
        {money.error && <p className="body-text">{money.error}</p>}
        {money.data && (
          <>
            <span className="with-friend">
              <Friend area="money" level={levelOf(friends, "money")} size={62} />
              <span className="big-number">
                <span className="big-number__value big-number__value--md">{shekels(money.data.today_total)}</span>
                <span className="big-number__context">{shekels(money.data.week_total)} this week</span>
              </span>
            </span>
            <CategoryBar items={money.data.by_category} />
          </>
        )}
      </Link>

      {body.data && <BodyTiles data={body.data} level={levelOf(friends, "body")} />}

      <MailCard timeZone={me.timezone} />
    </>
  );
}

type FriendsProps = { crew: Crew[]; pillars: Pillar[] | null; asleep: boolean; onCrew: (crew: Crew[]) => void };

/** The bubble and what goes with it. Who's picked lives here, so a tap redraws only this part of Home. */
function HomeFriends({ crew, pillars, asleep, onCrew }: FriendsProps) {
  const [picked, setPicked] = useState<Crew["area"] | null>(null);
  const friend = crew.find((c) => c.area === picked);

  // What the line under the bubble says: the picked friend's own words, or the one who needs you most.
  const needs = crew.filter((c) => !c.empty).sort((a, b) => a.level - b.level)[0];
  const speaking = friend ?? needs;
  const pillar = friend && pillars?.find((p) => p.name.toLowerCase() === friend.area);
  const line = pillar ? pillar.today_line : speaking ? speaking.line : "Tap someone to give them something small to look after.";
  const why = pillar
    ? pillar.reason
      ? `Because: ${pillar.reason}`
      : pillar.source_quote
        ? `From: ${pillar.source_quote}`
        : ""
    : !friend && speaking
      ? `${AREA_NAMES[speaking.area]} says. Tap anyone to hear more.`
      : "";

  return (
    <>
      <Bubble crew={crew} picked={picked} asleep={asleep} onPick={setPicked} />
      <CrewChips crew={crew} picked={picked} onPick={setPicked} />
      <Grow>
        <div className="home-says" aria-live="polite">
          <div key={picked ?? "all"} className="home-says__words">
            <p>{line}</p>
            {why && <span>{why}</span>}
          </div>
        </div>
        {friend && <FriendPanel key={friend.area} friend={friend} onCrew={onCrew} />}
      </Grow>
    </>
  );
}

const levelOf = (crew: Crew[] | null, area: Crew["area"]) => crew?.find((c) => c.area === area)?.level ?? 3;

const STARS = [
  [34, 96, 2],
  [96, 70, 1.4],
  [352, 92, 2],
  [318, 128, 1.3],
  [22, 236, 1.5],
  [368, 262, 1.7],
  [52, 366, 1.8],
  [338, 380, 1.4],
];

function Stars() {
  return (
    <svg className="stars" width="390" height="420" viewBox="0 0 390 420" aria-hidden="true">
      {STARS.map(([x, y, r]) => (
        <circle key={x} cx={x} cy={y} r={r} />
      ))}
    </svg>
  );
}

const MAIN_MEALS: MealType[] = ["breakfast", "lunch", "dinner"];

function BodyTiles({ data, level }: { data: BodyToday; level: number }) {
  const { suggestion, goal, done_this_week: done } = data;
  const doneToday = data.week.find((d) => d.date === data.today)?.workouts ?? [];
  const logged = new Set(data.meals.map((m) => m.meal_type));
  const value = doneToday.length ? doneToday.map((w) => w.workout_type).join(", ") : suggestion ? suggestion.workout_type : "Your way";
  const when = doneToday.length ? "Done" : suggestion ? (suggestion.time ? clock(suggestion.time) : "Any time today") : "Log anything you do";
  return (
    <div className="tiles">
      <Link to="/body" className="tile tile--body">
        <span className="tile__label">Workout</span>
        <Friend area="body" level={level} size={58} />
        <span className="tile__value">{value}</span>
        <span className="tile__detail">
          {when}
          {goal ? ` · ${done} of ${goal} this week` : ""}
        </span>
      </Link>
      <Link to="/body" className="tile">
        <span className="tile__label">Meals</span>
        <span className="tile__foot">
          {MAIN_MEALS.map((t) => (
            <span key={t} className={"tile__meal" + (logged.has(t) ? "" : " tile__meal--missing")}>
              <span className="tile__meal-dot" />
              {mealLabel(t)}
            </span>
          ))}
        </span>
        <span className="tile__detail">{MAIN_MEALS.filter((t) => logged.has(t)).length} of 3 today</span>
      </Link>
    </div>
  );
}
