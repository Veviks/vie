import { api } from "./api";

export type Kind = "text" | "chips" | "choice" | "time" | "money" | "harshness";
export type Message = { role: "vie" | "me"; text: string; skipped?: boolean };
export type Question = {
  key: string;
  section: number;
  kind: Kind;
  prompt: string;
  options: string[];
  optional: boolean;
  placeholder: string;
  samples: Record<string, string>;
};
export type Draft = { text: string; pillars: { name: string; line: string }[]; number: number };
export type BudgetRow = { name: string; amount: number };
export type WorkoutRow = {
  weekday: number;
  workout_type: string;
  time: string | null;
  duration_min: number;
  exercises: { name: string; sets: number; reps: string }[];
};
export type Reminders = { times: string[]; tone: string; harshness: string; quiet_start: string; quiet_end: string };
export type SetupSection = "budgets" | "routine" | "reminders" | "pillars";
export type Setup = {
  budgets: BudgetRow[];
  routine: WorkoutRow[];
  reminders: Reminders;
  pillars: string[];
  approved: Record<SetupSection, boolean>;
  replaces_routine: boolean;
};
export type Onboarding = {
  step: "chat" | "manifesto" | "setup" | "done";
  section: number;
  sections: string[];
  transcript: Message[];
  question: Question | null;
  draft: Draft | null;
  setup: Setup | null;
};

const post = (path: string, body: unknown = {}) => api<Onboarding>(`/api/onboarding${path}`, { method: "POST", body: JSON.stringify(body) });

export const onboardingApi = {
  get: () => api<Onboarding>("/api/onboarding"),
  answer: (key: string, value: string | string[]) => post("/answer", { key, value }),
  skip: (key: string) => post("/skip", { key }),
  back: () => post("/back"),
  draft: (note?: string) => post("/draft", note ? { note } : {}),
  manifesto: (text: string) => post("/manifesto", { text }),
  approve: (section: SetupSection, value?: unknown) => post(`/setup/${section}`, value === undefined ? {} : { value }),
  complete: () => post("/complete"),
};
