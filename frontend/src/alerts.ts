import { api } from "./api";

export type AlertKind = "money" | "reminders" | "insights" | "food";

export type Alert = {
  id: number;
  type: string;
  kind: AlertKind;
  title: string;
  body: string;
  deep_link: string | null;
  at: string;
  read: boolean;
  feedback: "ok" | "planned" | null;
  wants_feedback: boolean;
};

export type Inbox = { unread: number; days: { date: string; alerts: Alert[] }[] };

export type ReminderSlot = { at: string; sent: boolean; upcoming: boolean; title: string | null; body: string | null };

export type Tone = "gentle" | "balanced" | "tough_love";

export type Settings = {
  reminder_times: string[];
  reminder_tone: Tone;
  smart_before_workouts: boolean;
  smart_after_purchase: boolean;
  smart_ahead_of_pace: boolean;
  smart_late_night: boolean;
  smart_weekly_insight: boolean;
  smart_month_review: boolean;
  smart_mail_summary: boolean;
  smart_day_recap: boolean;
  money_harshness: "soft" | "direct" | "brutal";
  budget_cycle_day: number;
  quiet_hours_start: string | null;
  quiet_hours_end: string | null;
  track_calories: boolean;
  calorie_target: number | null;
  food_gap_alerts: boolean;
  food_summary_alerts: boolean;
  food_over_alerts: boolean;
  calorie_mode: "manual" | "calculated";
  sex: "female" | "male" | null;
  age: number | null;
  height_cm: number | null;
  weight_kg: number | null;
  goal: "lose" | "maintain" | "gain" | null;
  goal_pace: "gentle" | "steady" | null;
  palette: import("./theme").Palette;
  weekly_workout_goal: number | null;
};

const json = (body: unknown): RequestInit => ({ body: JSON.stringify(body) });

export const alertsApi = {
  inbox: (kind: "all" | AlertKind) => api<Inbox>(`/api/alerts?kind=${kind}`),
  unread: () => api<{ unread: number }>("/api/alerts/unread").then((r) => r.unread),
  read: (id: number) => api<Alert>(`/api/alerts/${id}/read`, { method: "POST" }),
  readAll: () => api<void>("/api/alerts/read-all", { method: "POST" }),
  feedback: (id: number, feedback: "ok" | "planned") =>
    api<Alert>(`/api/alerts/${id}/feedback`, { method: "POST", ...json({ feedback }) }),
  remindersToday: () => api<ReminderSlot[]>("/api/reminders/today"),
  settings: () => api<Settings>("/api/settings"),
  updateSettings: (changes: Partial<Settings>) => api<Settings>("/api/settings", { method: "PATCH", ...json(changes) }),
};
