import { api } from "./api";
import type { AreaKey } from "./friends";

/** The friends, small things, "Tell Vie anything", good night, Sit on it, and the year. */

export type SmallThing = { id: number; area: "mind" | "love"; name: string; done: boolean };
export type Crew = {
  area: "money" | "body" | "mind" | "love";
  percent: number;
  level: number; // 0 (having a hard day) to 4 (delighted)
  value: string;
  label: string;
  line: string;
  empty: boolean;
  things: SmallThing[];
};

export type Logged = { kind: "expense" | "workout" | "meal" | "task" | "small_thing"; id: number; area: Crew["area"]; what: string; where: string };
export type Told = { logged: Logged[]; missed: string[]; answer: string | null };

export type CheckIn = { date: string; mood: number; line: string | null; tomorrow: string | null };
export type Tonight = { date: string; evening: boolean; saved: CheckIn | null; notes: string[]; recent: CheckIn[] };

export type Recap = { date: string; text: string; rows: { area: Crew["area"] | "todo"; level: number; title: string; note: string }[] };

export type Pause = { id: number; name: string; price: number; put_aside: number; days_of_line: number | null; ask_at: string };
export type Pauses = { waiting: Pause[]; let_go: number };

export type YearGoal = {
  id: number;
  area: AreaKey;
  title: string;
  measure: "count" | "money" | "workouts" | "no_spend" | "thing";
  target: number;
  done: number;
  percent: number;
  level: number;
  note: string;
  how: string;
  said: string;
};
export type Choice = { text: string; react: string };
export type YearArea = { key: AreaKey; question: string; options: Choice[]; follow: string; follow_options: Choice[] };
export type YearTalk = {
  step: "hello" | "dream" | "areas" | "ask" | "room" | "plan";
  dream: string;
  areas: AreaKey[];
  at: number;
  answers: Partial<Record<AreaKey, string[]>>;
  follows: Partial<Record<AreaKey, { follow: string; options: string[] }>>;
  room: number | null;
};
export type Year = {
  year: number;
  tab_open: boolean;
  day: number; // 0 before the year starts
  days_in_year: number;
  days: (AreaKey | "lived" | null)[];
  goals: YearGoal[];
  talk: Partial<YearTalk>;
  areas: YearArea[];
  sparks: string[];
  room: Choice[];
};
export type GoalDraft = {
  area: AreaKey;
  title: string; // with {n} where the number goes
  measure: YearGoal["measure"];
  target: number;
  step: number;
  how: string;
  said: string;
  small_thing: string | null;
};

const send = (method: string, body?: unknown): RequestInit => ({ method, ...(body === undefined ? {} : { body: JSON.stringify(body) }) });

export const crewApi = {
  all: () => api<Crew[]>("/api/crew"),
  add: (area: SmallThing["area"], name: string) => api<Crew[]>("/api/small-things", send("POST", { area, name })),
  tick: (id: number, done: boolean) => api<Crew[]>(`/api/small-things/${id}/today`, send("PUT", { done })),
  remove: (id: number) => api<void>(`/api/small-things/${id}`, send("DELETE")),
};

export const tellApi = {
  tell: (text: string) => api<Told>("/api/tell", send("POST", { text })),
  /** Take back one thing that was just logged. */
  undo: ({ kind, id }: Logged) =>
    kind === "small_thing"
      ? crewApi.tick(id, false)
      : api<void>({ expense: `/api/expenses/${id}`, workout: `/api/body/workouts/${id}`, meal: `/api/body/meals/${id}`, task: `/api/tasks/${id}` }[kind], send("DELETE")),
};

export const checkInApi = {
  tonight: () => api<Tonight>("/api/check-in"),
  recap: () => api<Recap>("/api/check-in/recap"),
  save: (mood: number, line: string, tomorrow: string) => api<Tonight>("/api/check-in", send("PUT", { mood, line: line || null, tomorrow: tomorrow || null })),
};

export const pausesApi = {
  all: () => api<Pauses>("/api/pauses"),
  one: (id: number) => api<Pause>(`/api/pauses/${id}`),
  add: (text: string) => api<Pause>("/api/pauses", send("POST", { text })),
  decide: (id: number, choice: "drop" | "wish" | "buy") => api<Pauses>(`/api/pauses/${id}/decide`, send("POST", { choice })),
};

export const yearApi = {
  tab: () => api<{ year: number; open: boolean }>("/api/year/tab"),
  get: () => api<Year>("/api/year"),
  saveTalk: (talk: YearTalk) => api<void>("/api/year/talk", send("PUT", talk)),
  hear: (dream: string) => api<{ areas: AreaKey[] }>("/api/year/hear", send("POST", { dream })),
  react: (area: AreaKey, question: "main" | "follow", text: string) =>
    api<{ react: string; follow: string | null; options: string[] | null }>("/api/year/react", send("POST", { area, question, text })),
  build: (dream: string, answers: { area: AreaKey; main: string; follow: string }[], room: number) =>
    api<GoalDraft[]>("/api/year/build", send("POST", { dream, answers, room })),
  approve: (goals: GoalDraft[], room: number) => api<Year>("/api/year/goals", send("POST", { goals, room })),
  progress: (id: number, amount: string, takeBack = false) => api<Year>(`/api/year/goals/${id}/progress`, send("POST", { amount, take_back: takeBack })),
  remove: (id: number) => api<Year>(`/api/year/goals/${id}`, send("DELETE")),
};
