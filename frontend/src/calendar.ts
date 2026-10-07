import { api } from "./api";

export type CalendarEvent = {
  id: string;
  title: string;
  start: string | null;
  end: string | null;
  all_day: boolean;
  location: string | null;
  is_workout: boolean;
  is_next: boolean;
};

export type CalendarToday = { connected: boolean; available: boolean; can_edit: boolean; events: CalendarEvent[] };

export type AgendaItem = {
  kind: "event" | "task";
  id: string;
  title: string;
  start: string | null;
  end: string | null;
  all_day: boolean;
  done: boolean;
  is_next: boolean;
};

export type Week = {
  connected: boolean;
  available: boolean;
  can_edit: boolean;
  days: { date: string; items: AgendaItem[] }[];
};

export type EventInput = { title: string; date: string; start?: string | null; end?: string | null; all_day: boolean };

export const calendarApi = {
  today: () => api<CalendarToday>("/api/calendar/today"),
  week: (start?: string) => api<Week>(`/api/calendar/week${start ? `?start=${start}` : ""}`),
  addEvent: (event: EventInput) => api<CalendarEvent>("/api/calendar/events", { method: "POST", body: JSON.stringify(event) }),
  changeEvent: (id: string, event: EventInput) =>
    api<CalendarEvent>(`/api/calendar/events/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(event) }),
  deleteEvent: (id: string) => api<void>(`/api/calendar/events/${encodeURIComponent(id)}`, { method: "DELETE" }),
};
