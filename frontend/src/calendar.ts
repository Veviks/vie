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
  calendar_id: string;
  color: string | null;
};

export type GoogleCalendar = {
  id: string;
  name: string;
  color: string | null;
  primary: boolean;
  writable: boolean;
  selected: boolean;
  receives_new: boolean;
};

export type CalendarChoice = { can_list: boolean; calendars: GoogleCalendar[] };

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
  calendar_id: string | null;
  color: string | null;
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
  /** Whole weeks (Sunday to Saturday) covering the month, like "2026-12". */
  month: (month: string) => api<Week>(`/api/calendar/month?month=${month}`),
  addEvent: (event: EventInput) => api<CalendarEvent>("/api/calendar/events", { method: "POST", body: JSON.stringify(event) }),
  changeEvent: (id: string, calendarId: string, event: EventInput) =>
    api<CalendarEvent>(`/api/calendar/events/${encodeURIComponent(id)}?calendar_id=${encodeURIComponent(calendarId)}`, {
      method: "PATCH",
      body: JSON.stringify(event),
    }),
  deleteEvent: (id: string, calendarId: string) =>
    api<void>(`/api/calendar/events/${encodeURIComponent(id)}?calendar_id=${encodeURIComponent(calendarId)}`, { method: "DELETE" }),
  calendars: () => api<CalendarChoice>("/api/calendar/calendars"),
  chooseCalendars: (read: string[], write: string) =>
    api<CalendarChoice>("/api/calendar/calendars", { method: "PUT", body: JSON.stringify({ read, write }) }),
};
